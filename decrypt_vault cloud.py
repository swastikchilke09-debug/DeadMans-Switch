from cryptography.fernet import Fernet

key = open("secret.key", "rb").read()
encrypted_data = open("vault.enc", "rb").read()

decrypted_data = Fernet(key).decrypt(encrypted_data)
print(decrypted_data.decode())