from Crypto.PublicKey import RSA


def generate_keys(private_path="keys/private.pem", public_path="keys/public.pem"):
    key = RSA.generate(2048)
    private_key = key.export_key()
    public_key = key.publickey().export_key()

    with open(private_path, "wb") as f:
        f.write(private_key)
    with open(public_path, "wb") as f:
        f.write(public_key)


if __name__ == "__main__":
    import os

    os.makedirs("keys", exist_ok=True)
    generate_keys()
    print("Generated keys in ./keys")
