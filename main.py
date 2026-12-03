import os
import time
import smtplib
from pathlib import Path
from email.message import EmailMessage
import functions_framework
from google.cloud import firestore, storage

CHECK_IN_PAGE = Path(__file__).with_name("safe.html").read_text(encoding="utf-8")

# Connect to Firestore
db = firestore.Client()
DOC_REF = db.collection("vault_status").document("user_1")

# FAST TEST TIMERS (in seconds)
REMINDER_SECONDS = 60   # 1 minute: Send "Are you okay?" email
DEADLINE_SECONDS = 120  # 2 minutes: Send encrypted vault to family

def send_email(to_email, subject, body, attachment_bytes=None, attachment_name=None):
    sender_email = os.environ.get("SENDER_EMAIL")
    app_password = os.environ.get("APP_PASSWORD")

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = to_email
    msg.set_content(body)

    if attachment_bytes and attachment_name:
        msg.add_attachment(
            attachment_bytes,
            maintype="application",
            subtype="octet-stream",
            filename=attachment_name
        )

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(sender_email, app_password)
        smtp.send_message(msg)


# FUNCTION 1: You click this link to prove you are okay
@functions_framework.http
def check_in(request):
    _ = request
    DOC_REF.set({
        "last_checkin": time.time(),
        "reminder_sent": False,
        "alert_sent": False
    })
    return CHECK_IN_PAGE, 200


# FUNCTION 2: Cloud Scheduler calls this every 1 minute
@functions_framework.http
def check_dead_man_switch(request):
    _ = request
    doc = DOC_REF.get()
    if not doc.exists:
        return "No check-in found yet. Visit your check_in link first.", 200

    data = doc.to_dict()
    last_checkin = data.get("last_checkin", time.time())
    reminder_sent = data.get("reminder_sent", False)
    alert_sent = data.get("alert_sent", False)

    elapsed = time.time() - last_checkin

    owner_email = os.environ.get("OWNER_EMAIL")
    family_email = os.environ.get("FAMILY_EMAIL")
    checkin_url = os.environ.get("CHECKIN_URL")
    bucket_name = os.environ.get("BUCKET_NAME")

    # CASE 1: Deadline passed (2 minutes) -> Email vault to family
    if elapsed >= DEADLINE_SECONDS and not alert_sent:
        storage_client = storage.Client()
        bucket = storage_client.bucket(bucket_name)
        blob = bucket.blob("vault.enc")
        vault_bytes = blob.download_as_bytes()

        send_email(
            to_email=family_email,
            subject="EMERGENCY: Digital Legacy Vault Released",
            body="The owner did not respond to their safety check-in. Their encrypted vault file (vault.enc) is attached to this email.",
            attachment_bytes=vault_bytes,
            attachment_name="vault.enc"
        )
        DOC_REF.update({"alert_sent": True})
        return "Deadline missed! Vault sent to family.", 200

    # CASE 2: 1 minute passed -> Send "Are you okay?" check-in link to owner
    if elapsed >= REMINDER_SECONDS and not reminder_sent:
        send_email(
            to_email=owner_email,
            subject="Are you okay? Please Check In",
            body=f"Please click this link to reset your safety timer:\n\n{checkin_url}\n\nIf you do not click it soon, your vault will be sent to your family."
        )
        DOC_REF.update({"reminder_sent": True})
        return "Reminder email sent to owner.", 200

    return f"All good. Time since last check-in: {int(elapsed)} seconds.", 200
