import json
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings

FAILED_REQUEST_STATUSES = {"failed", "failure", "declined", "cancelled", "canceled"}


class RelworxError(Exception):
    def __init__(self, message, *, uncertain=False, status_code=None, code="", payload=None):
        super().__init__(message)
        self.uncertain = uncertain
        self.status_code = status_code
        self.code = code
        self.payload = payload or {}


def _authenticated_request(url, *, data=None, method="GET"):
    request = Request(
        url,
        data=json.dumps(data).encode("utf-8") if data is not None else None,
        headers={
            "Authorization": f"Bearer {settings.RELWORX_API_KEY}",
            "Accept": "application/vnd.relworx.v2",
            "User-Agent": "BKFootballPredictions/1.0",
            **({"Content-Type": "application/json"} if data is not None else {}),
        },
        method=method,
    )
    try:
        with urlopen(request, timeout=settings.RELWORX_REQUEST_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        error_payload = {}
        try:
            error_payload = json.loads(error.read().decode("utf-8"))
            detail = error_payload.get("message") if isinstance(error_payload, dict) else None
        except (ValueError, AttributeError):
            detail = None
        raise RelworxError(
            detail or "The payment provider rejected this request.",
            uncertain=method == "POST" and (error.code >= 500 or error.code == 408),
            status_code=error.code,
            code=str(error_payload.get("code", "")) if isinstance(error_payload, dict) else "",
            payload=error_payload if isinstance(error_payload, dict) else {},
        ) from error
    except (URLError, TimeoutError, ValueError) as error:
        raise RelworxError(
            "Relworx has not confirmed whether the request was received. Please check again shortly.",
            uncertain=True,
        ) from error


def request_mobile_money_payment(payment):
    if not settings.RELWORX_API_KEY or not settings.RELWORX_ACCOUNT_NO:
        raise RelworxError("Payments are temporarily unavailable.")

    url = f"{settings.RELWORX_API_BASE_URL.rstrip('/')}/api/mobile-money/request-payment"
    payload = {
        "account_no": settings.RELWORX_ACCOUNT_NO,
        "reference": payment.reference,
        "msisdn": payment.payer_msisdn,
        "currency": payment.currency,
        "amount": float(payment.amount),
        "description": f"{payment.product_name} access",
    }
    result = _authenticated_request(url, data=payload, method="POST")

    if not isinstance(result, dict) or (result.get("success") is not False and not result.get("internal_reference")):
        raise RelworxError("Relworx did not return a payment reference.", uncertain=True)
    if not result.get("success"):
        raise RelworxError(result.get("message") or "The payment request could not be started.")
    return result


def check_mobile_money_payment(payment):
    if not settings.RELWORX_API_KEY or not settings.RELWORX_ACCOUNT_NO:
        raise RelworxError("Payments are temporarily unavailable.")
    query = urlencode({
        # Relworx accepts the provider reference or the original customer reference.
        # The latter recovers requests whose initiation response timed out locally.
        "internal_reference": payment.internal_reference or payment.reference,
        "account_no": settings.RELWORX_ACCOUNT_NO,
    })
    url = f"{settings.RELWORX_API_BASE_URL.rstrip('/')}/api/mobile-money/check-request-status?{query}"
    result = _authenticated_request(url)
    if not isinstance(result, dict):
        raise RelworxError("Relworx returned an invalid payment status.", uncertain=True)
    request_status = str(result.get("request_status") or result.get("status") or "").strip().lower()
    if not result.get("success") and request_status not in FAILED_REQUEST_STATUSES:
        raise RelworxError(result.get("message") or "The payment status could not be checked.", payload=result)
    return result


def request_mobile_money_payout(payout):
    if not settings.RELWORX_PAYOUTS_ENABLED:
        raise RelworxError("Relworx API payouts are not enabled for this account.")
    if not settings.RELWORX_API_KEY or not settings.RELWORX_ACCOUNT_NO:
        raise RelworxError("Payouts are temporarily unavailable.")
    url = f"{settings.RELWORX_API_BASE_URL.rstrip('/')}/api/mobile-money/send-payment"
    payload = {
        "account_no": settings.RELWORX_ACCOUNT_NO,
        "reference": payout.reference,
        "msisdn": payout.destination_msisdn,
        "currency": payout.currency,
        "amount": float(payout.amount),
        "description": f"BK {payout.beneficiary.title()} wallet payout",
    }
    result = _authenticated_request(url, data=payload, method="POST")
    if not result.get("success"):
        raise RelworxError(result.get("message") or "The payout request was rejected.", payload=result)
    return result


def check_mobile_money_payout(payout):
    query = urlencode({
        "internal_reference": payout.provider_request_id or payout.reference,
        "account_no": settings.RELWORX_ACCOUNT_NO,
    })
    url = f"{settings.RELWORX_API_BASE_URL.rstrip('/')}/api/mobile-money/check-request-status?{query}"
    result = _authenticated_request(url)
    if not result.get("success"):
        raise RelworxError(result.get("message") or "The payout status could not be checked.")
    return result


def check_wallet_balance(currency="UGX"):
    if not settings.RELWORX_API_KEY or not settings.RELWORX_ACCOUNT_NO:
        raise RelworxError("Relworx balance is not configured.")
    query = urlencode({"account_no": settings.RELWORX_ACCOUNT_NO, "currency": currency})
    url = f"{settings.RELWORX_API_BASE_URL.rstrip('/')}/api/mobile-money/check-wallet-balance?{query}"
    result = _authenticated_request(url)
    if not result.get("success"):
        raise RelworxError(result.get("message") or "The provider wallet balance is unavailable.")
    return result
