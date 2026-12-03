"""OpenAPI schema generation shared by every app."""

from drf_spectacular.openapi import AutoSchema


class AppTaggedAutoSchema(AutoSchema):
    """Group endpoints in Swagger UI by the app that owns the view."""

    def get_tags(self) -> list[str]:
        # Plans and events live under /clubs/{slug}/ URLs, so grouping by URL would put them
        # all under "clubs". The view's module (apps.<app>.api.views) names the real owner.
        module = self.view.__module__
        if module.startswith("apps."):
            return [module.split(".")[1]]
        return super().get_tags()
