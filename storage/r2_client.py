import asyncio
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError

from config.config import get_settings


@lru_cache
def _client():
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.R2_ENDPOINT_URL,
        region_name="auto",
        aws_access_key_id=settings.R2_ACCESS_KEY_ID,
        aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
    )


async def upload_file(key: str, data: bytes, content_type: str) -> str:
    settings = get_settings()
    await asyncio.to_thread(
        _client().put_object,
        Bucket=settings.R2_BUCKET_NAME,
        Key=key,
        Body=data,
        ContentType=content_type,
    )
    return key


async def download_file(key: str) -> bytes:
    return await asyncio.to_thread(_download_file_sync, key)


async def delete_file(key: str) -> None:
    settings = get_settings()
    await asyncio.to_thread(
        _client().delete_object,
        Bucket=settings.R2_BUCKET_NAME,
        Key=key,
    )


async def generate_signed_url(key: str, expires_in: int = 600) -> str | None:
    exists = await asyncio.to_thread(file_exists, key)
    if not exists:
        return None
    return await asyncio.to_thread(_generate_signed_url_sync, key, expires_in)


def file_exists(key: str) -> bool:
    settings = get_settings()
    try:
        _client().head_object(Bucket=settings.R2_BUCKET_NAME, Key=key)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code")
        if code in {"404", "NoSuchKey", "NotFound"}:
            return False
        raise
    return True


def _download_file_sync(key: str) -> bytes:
    settings = get_settings()
    response = _client().get_object(Bucket=settings.R2_BUCKET_NAME, Key=key)
    return response["Body"].read()


def _generate_signed_url_sync(key: str, expires_in: int) -> str:
    settings = get_settings()
    return _client().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.R2_BUCKET_NAME, "Key": key},
        ExpiresIn=expires_in,
    )
