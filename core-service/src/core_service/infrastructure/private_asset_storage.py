"""Adapter penandatanganan dan penghapusan Supabase Storage untuk aset privat laporan."""

from __future__ import annotations

import os
import re

import httpx


class PrivateAssetStorageConfigurationError(RuntimeError):
    """Private Storage configuration or provider response is unsafe."""


_BUCKET = re.compile(r"^[a-z0-9][a-z0-9-]{2,62}$")


class SupabasePrivateAssetGateway:
    """Issue short-lived reads and delete reconciled keys with service credentials."""

    def __init__(
        self, *, base_url: str, service_key: str, bucket: str,
        expiry_seconds: int = 120, client: httpx.AsyncClient | None = None,
    ) -> None:
        """Mengikat konfigurasi immutable dan client milik lifespan atau pemilik adapter."""
        if (
            not base_url.startswith("https://")
            or not service_key.strip()
            or not _BUCKET.fullmatch(bucket)
            or not 30 <= expiry_seconds <= 600
        ):
            raise PrivateAssetStorageConfigurationError("private asset Storage configuration is invalid")
        self._base_url = base_url.rstrip("/")
        self._service_key = service_key
        self._bucket = bucket
        self._expiry_seconds = expiry_seconds
        self._owns_client = client is None
        self._client = client if client is not None else httpx.AsyncClient(timeout=10.0)

    @classmethod
    def from_environment(cls, *, client: httpx.AsyncClient | None = None) -> "SupabasePrivateAssetGateway":
        """Fail closed when a production asset endpoint lacks a signing boundary."""

        raw_expiry = os.getenv("SUPABASE_REPORT_ASSET_URL_TTL_SECONDS", "120")
        try:
            expiry = int(raw_expiry)
        except ValueError as exc:
            raise PrivateAssetStorageConfigurationError("SUPABASE_REPORT_ASSET_URL_TTL_SECONDS must be an integer") from exc
        return cls(
            base_url=os.getenv("SUPABASE_URL", "").strip(),
            service_key=os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip(),
            bucket=os.getenv("SUPABASE_REPORT_ASSET_BUCKET", "private-report-assets").strip(),
            expiry_seconds=expiry,
            client=client,
        )

    async def aclose(self) -> None:
        """Menutup client yang dibuat adapter; client injeksi tetap dimiliki lifespan pemanggil."""
        if self._owns_client:
            await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        """Membangun header autentikasi layanan privat tanpa membagikannya antarpermintaan."""
        return {"Authorization": f"Bearer {self._service_key}", "apikey": self._service_key}

    async def signed_read_url(self, object_key: str) -> str:
        """Create a bounded Storage link without leaking the service credential."""

        response = await self._client.post(
            f"{self._base_url}/storage/v1/object/sign/{self._bucket}/{object_key}",
            headers=self._headers(), json={"expiresIn": self._expiry_seconds},
        )
        if response.status_code != 200:
            raise PrivateAssetStorageConfigurationError("private asset signing did not succeed")
        value = response.json().get("signedURL")
        if not isinstance(value, str) or not value.startswith("/"):
            raise PrivateAssetStorageConfigurationError("private asset signing response is invalid")
        path = value if value.startswith("/storage/v1/") else f"/storage/v1{value}"
        return f"{self._base_url}{path}"

    async def delete_objects(self, object_keys: tuple[str, ...]) -> None:
        """Delete a bounded reconciled key set from the dedicated private bucket."""

        if not object_keys:
            return
        response = await self._client.request(
            "DELETE", f"{self._base_url}/storage/v1/object/{self._bucket}",
            headers=self._headers(), json={"prefixes": list(object_keys)},
        )
        if response.status_code not in {200, 204}:
            raise PrivateAssetStorageConfigurationError("private asset deletion did not succeed")


__all__ = ["PrivateAssetStorageConfigurationError", "SupabasePrivateAssetGateway"]
