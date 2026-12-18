from django.http import HttpResponse


def index(request):
    return HttpResponse(
        "abouts.me platform foundation. Profile creation is not available yet.",
        content_type="text/plain; charset=utf-8",
    )
