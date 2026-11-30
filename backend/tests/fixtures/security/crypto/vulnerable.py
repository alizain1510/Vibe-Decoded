"""Intentional weak cryptography examples."""
import hashlib
import random

from Crypto.Cipher import AES, DES


def hash_password(password):
    return hashlib.md5(password.encode()).hexdigest()


def reset_token():
    return str(random.randint(100000, 999999))


def encrypt(data):
    cipher = AES.new(b"0123456789abcdef", AES.MODE_ECB)
    return cipher.encrypt(data)


def legacy(data, key):
    return DES.new(key, DES.MODE_CBC).encrypt(data)
