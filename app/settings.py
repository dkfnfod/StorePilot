import os


def database_url():
    return os.getenv(
        "DATABASE_URL", "postgresql+asyncpg://postgres:localdemo@localhost:55432/store"
    )


def model_config(kind):
    """聊天和向量可以指向不同兼容服务。仅在显式 real 模式构造客户端。"""
    from urllib.parse import urlparse

    from .db import require

    name = os.getenv(kind + "_MODEL", "").strip()
    key = os.getenv(kind + "_API_KEY") or os.getenv("OPENAI_API_KEY")
    endpoint = (
        os.getenv(kind + "_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or "https://api.openai.com/v1"
    )
    parsed = urlparse(endpoint)
    require(
        name
        and key
        and parsed.hostname
        and not parsed.username
        and not parsed.query
        and (
            parsed.scheme == "https"
            or (
                parsed.scheme == "http"
                and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            )
        ),
        503,
        "config",
        kind + " 模型名、密钥或地址未正确配置",
    )
    return dict(model=name, api_key=key, base_url=endpoint, timeout=15, max_retries=1)
