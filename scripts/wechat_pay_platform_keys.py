"""Get this merchant's authenticated WeChat Pay certificate public keys.
Run inside dis-cloud. The only stdout is public verification material.
"""
import base64
import datetime
import hashlib
import json
import os
import time
import requests
from cryptography import x509
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import padding
from services.billing import wechat_pay as w

def load_keys():
    path = "/v3/certificates"
    response = requests.get("https://api.mch.weixin.qq.com"+path,
                            headers=w._auth_header("GET",path), timeout=12, allow_redirects=False)
    if response.status_code!=200:
        raise ValueError("certificate lookup failed")
    h=response.headers
    now=int(time.time())
    ts=h["Wechatpay-Timestamp"]
    if abs(now-int(ts))>300:
        raise ValueError("stale certificate response")
    nonce=h["Wechatpay-Nonce"]
    data=(ts+"\n"+nonce+"\n").encode()+response.content+b"\n"
    keys={}
    verified=False
    for item in response.json()["data"]:
        envelope=item["encrypt_certificate"]
        if envelope["algorithm"]!="AEAD_AES_256_GCM" or envelope["associated_data"]!="certificate":
            raise ValueError("invalid certificate envelope")
        cert=x509.load_pem_x509_certificate(w._decrypt_aes_gcm(envelope))
        serial=format(cert.serial_number,"X")
        if serial!=item["serial_no"].upper() or serial in keys:
            raise ValueError("certificate identity mismatch")
        dt=datetime.timezone.utc
        begin=int(cert.not_valid_before.replace(tzinfo=dt).timestamp())
        end=int(cert.not_valid_after.replace(tzinfo=dt).timestamp())
        if now>=end: continue
        key=cert.public_key()
        if key.key_size<2048: raise ValueError("wrong public key size")
        if serial==h["Wechatpay-Serial"].upper() and begin<=now<end:
            key.verify(base64.b64decode(h["Wechatpay-Signature"],validate=True),data,padding.PKCS1v15(),hashes.SHA256())
            verified=True
        keys[serial]={"from":begin,"until":end,"pem":key.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode()}
    if not verified or not keys:raise ValueError("no verified certificate response")
    return {"merchant":hashlib.sha256(os.environ["WECHAT_PAY_MCH_ID"].encode()).hexdigest(),"keys":keys}

if __name__=="__main__":
    print(json.dumps(load_keys(),separators=(",",":"),sort_keys=True))
