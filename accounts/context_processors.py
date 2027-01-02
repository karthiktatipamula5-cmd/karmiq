def unread_notifications_count(request):
    """Expose unread notifications, latest 5, and unread messages count to navbar."""
    if request.user.is_authenticated:
        qs = request.user.notifications.all()
        from django.db.models import Q
        from services.models import Message
        unread_messages = (
            Message.objects.filter(
                Q(conversation__customer=request.user) | Q(conversation__worker=request.user),
                is_read=False,
            )
            .exclude(sender=request.user)
            .count()
        )
        return {
            'unread_notifications_count': qs.filter(is_read=False).count(),
            'recent_navbar_notifications': list(qs[:5]),
            'unread_messages_count': unread_messages,
        }
    return {
        'unread_notifications_count': 0,
        'recent_navbar_notifications': [],
        'unread_messages_count': 0,
    }
