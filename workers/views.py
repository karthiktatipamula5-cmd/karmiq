from django.shortcuts import render


def worker_list(request):
    """Placeholder page for the upcoming skilled worker directory."""
    selected_service = request.GET.get('service', '').strip()
    return render(
        request,
        'workers/worker_list.html',
        {'selected_service': selected_service},
    )
