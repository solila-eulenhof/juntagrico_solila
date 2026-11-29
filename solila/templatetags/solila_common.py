from html import unescape

from django import template
from django.template.defaultfilters import linebreaksbr, urlize
from django.utils.html import escape
from juntagrico.config import Config
from juntagrico.templatetags.juntagrico import common

from solila.membership import membership_requires_staff_review


register = template.Library()
register.filter('membership_requires_staff_review', membership_requires_staff_review)


@register.filter
def richtext(value):
    if Config.using_richtext():
        return common.richtext(value)
    # Cleanup stores HTML entities even for plain-text descriptions. Decode
    # once, then escape all markup before linkifying and retaining line breaks.
    return linebreaksbr(urlize(escape(unescape(str(value or "")))))
