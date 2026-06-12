import base64
import requests
from datetime import datetime, timedelta
from typing import Optional
from dotenv import load_dotenv
import os

load_dotenv()


class MpesaClient:

    SANDBOX_URL = "https://sandbox.safaricom.co.ke"
    PRODUCTION_URL = "https://api.safaricom.co.ke"

    def __init__(self):
        self.consumer_key = os.getenv("MPESA_CONSUMER_KEY")
        self.consumer_secret = os.getenv("MPESA_CONSUMER_SECRET")
        self.shortcode = os.getenv("MPESA_SHORTCODE")
        self.passkey = os.getenv("MPESA_PASSKEY")
        self.callback_url = os.getenv("MPESA_CALLBACK_URL")
        env = os.getenv("MPESA_ENV", "sandbox")
        self.base_url = self.SANDBOX_URL if env == "sandbox" else self.PRODUCTION_URL

        self._access_token: Optional[str] = None
        self._token_expiry: Optional[datetime] = None

    def get_access_token(self) -> str:
        if self._access_token and datetime.now() < self._token_expiry:
            return self._access_token

        credentials = base64.b64encode(
            f"{self.consumer_key}:{self.consumer_secret}".encode()
        ).decode()

        url = f"{self.base_url}/oauth/v1/generate?grant_type=client_credentials"

        response = requests.get(
            url,
            headers={"Authorization": f"Basic {credentials}"},
            timeout=30,
        )
        response.raise_for_status()
        data = response.json()

        self._access_token = data["access_token"]
        self._token_expiry = datetime.now() + timedelta(minutes=55)

        return self._access_token

    def _get_timestamp(self) -> str:
        return datetime.now().strftime("%Y%m%d%H%M%S")

    def _generate_password(self, timestamp: str) -> str:
        raw = f"{self.shortcode}{self.passkey}{timestamp}"
        return base64.b64encode(raw.encode()).decode()

    def stk_push(
        self,
        phone: str,
        amount: int,
        reference: str,
        description: str,
    ) -> dict:
        token = self.get_access_token()
        timestamp = self._get_timestamp()
        password = self._generate_password(timestamp)

        payload = {
            "BusinessShortCode": self.shortcode,
            "Password": password,
            "Timestamp": timestamp,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": amount,
            "PartyA": phone,
            "PartyB": self.shortcode,
            "PhoneNumber": phone,
            "CallBackURL": self.callback_url,
            "AccountReference": reference,
            "TransactionDesc": description,
        }

        url = f"{self.base_url}/mpesa/stkpush/v1/processrequest"

        response = requests.post(
            url,
            json=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            timeout=30,
        )
        response.raise_for_status()
        return response.json()