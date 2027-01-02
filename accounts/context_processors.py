def unread_notifications_count(request):
    """Expose unread count and latest 5 notifications to navbar for logged-in users."""
    if request.user.is_authenticated:
        qs = request.user.notifications.all()
        return {
            'unread_notifications_count': qs.filter(is_read=False).count(),
            'recent_navbar_notifications': list(qs[:5]),
        }
    return {
        'unread_notifications_count': 0,
        'recent_navbar_notifications': [],
    }
