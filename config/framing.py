from django.utils.deprecation import MiddlewareMixin


class TelegramFramePolicy(MiddlewareMixin):
    def process_response(self, request, response):
        if request.path.startswith('/admin/'):
            return response
        response.xframe_options_exempt = True
        response.headers['Content-Security-Policy'] = (
            "frame-ancestors 'self' https://web.telegram.org https://webk.telegram.org https://webz.telegram.org"
        )
        return response
