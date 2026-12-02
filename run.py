"""uvicorn entrypoint: python run.py"""

import uvicorn

from app.config import get_settings, validate_settings


def main() -> None:
    settings = get_settings()
    validate_settings(settings)  # refuse an unsafe prod configuration
    uvicorn.run(
        "app.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        # Behind the host's proxy (Render/Antideploy) the request scheme
        # and host arrive via X-Forwarded-* headers; trusting them keeps
        # generated URLs on the public https address instead of the
        # internal http one (mixed-content breakage otherwise).
        proxy_headers=True,
        forwarded_allow_ips="*" if settings.environment == "prod" else "127.0.0.1",
    )


if __name__ == "__main__":
    main()
