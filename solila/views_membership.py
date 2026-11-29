from functools import wraps

from django.db import transaction
from django.shortcuts import render
from juntagrico.config import Config

from solila.membership import MembershipStaffReviewRequired, membership_requires_staff_review


def staff_review_for_cancellation(view):
    """Guard membership, signup and invitation entry points before any writes."""
    @wraps(view)
    def guarded(request, *args, **kwargs):
        def contact_staff():
            return render(request, 'solila/membership_staff_review.html', {
                'staff_email': Config.contacts('general'),
            })

        if request.user.is_authenticated and membership_requires_staff_review(request.user.member):
            return contact_staff()
        try:
            # Also roll back changes made before the shared form's save guard
            # if the cancellation state changes while a request is in progress.
            with transaction.atomic():
                return view(request, *args, **kwargs)
        except MembershipStaffReviewRequired:
            return contact_staff()

    return guarded
