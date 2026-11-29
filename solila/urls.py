"""solila URL Configuration

The `urlpatterns` list routes URLs to views. 
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  url(r'^$', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  url(r'^$', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.conf.urls import url, include
    2. Add a URL to urlpatterns:  url(r'^blog/', include('blog.urls'))
"""

from django.conf.urls import include
from django.urls import path, re_path
from django.contrib import admin
import juntagrico
from juntagrico.views import create_subscription, membership, signup

from solila.views_membership import staff_review_for_cancellation

urlpatterns = [
    re_path(r'^admin/', admin.site.urls),
    path('my/membership/create', staff_review_for_cancellation(membership.create), name='membership-create'),
    path('subscription/create/membership/',
         staff_review_for_cancellation(create_subscription.SelectMembershipView.as_view()), name='cs-membership'),
    path('subscription/create/summary/',
         staff_review_for_cancellation(create_subscription.SummaryView.as_view()), name='cs-summary'),
    path('signup/invitation/existing/<str:key>',
         staff_review_for_cancellation(signup.invitation_to_existing), name='invitation-existing'),
    re_path(r'^', include('juntagrico.urls')),
    # re_path(r'^$', juntagrico.views.home),
    re_path(r'^impersonate/', include('impersonate.urls')),
]
