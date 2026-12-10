class SecurityHeadersMiddleware:
    """Adds a strict Content-Security-Policy. All scripts/styles/fonts are served from our own origin."""

    CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
           "font-src 'self'; connect-src 'self'; manifest-src 'self'; worker-src 'self'; "
           "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", self.CSP)
        response.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.user.is_authenticated if hasattr(request, "user") else False:
            # Financial pages must never be stored by the browser or a shared proxy.
            response["Cache-Control"] = "no-store, private"
        return response
