# Django settings for solila project.
import os

from juntagrico import defaults

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SECRET_KEY = os.environ.get('JUNTAGRICO_SECRET_KEY', "s0m3_s3kr1t_k3y")

DEBUG = os.environ.get("JUNTAGRICO_DEBUG", "True") == "True"

ALLOWED_HOSTS = ['solila.juntagrico.science', 'localhost', 'juntagrico.solila-eulenhof.ch', '127.0.0.1']

# Application definition

INSTALLED_APPS = [
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.sites',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'juntagrico.apps.JuntagricoAdminConfig',
    'solila',
    'juntagrico',
    'import_export',
    'impersonate',
    'crispy_forms',
    'crispy_bootstrap4',
    'django_select2',
    'djrichtextfield',
    'adminsortable2',
    'polymorphic',
]

ROOT_URLCONF = 'solila.urls'

DATABASES = {
    'default': {
        'ENGINE': os.environ.get('JUNTAGRICO_DATABASE_ENGINE', 'django.db.backends.postgresql'),
        'NAME': os.environ.get('JUNTAGRICO_DATABASE_NAME', 'juntagrico'),
        'USER': os.environ.get('JUNTAGRICO_DATABASE_USER', 'solila'),
        # ''junatagrico', # The following settings are not used with sqlite3:
        'PASSWORD': os.environ.get('JUNTAGRICO_DATABASE_PASSWORD', 'solila'),  # ''junatagrico',
        'HOST': os.environ.get('JUNTAGRICO_DATABASE_HOST', 'localhost'),
        # 'localhost', # Empty for localhost through domain sockets or '127.0.0.1' for localhost through TCP.
        'PORT': os.environ.get('JUNTAGRICO_DATABASE_PORT', '5432'),  # ''', # Set to empty string for default.
        # 'ENGINE': os.environ.get('JUNTAGRICO_DATABASE_ENGINE','django.db.backends.sqlite3'),
        # 'NAME': os.environ.get('JUNTAGRICO_DATABASE_NAME','solila.db'),
        # 'USER': os.environ.get('JUNTAGRICO_DATABASE_USER'), #''junatagrico', # The following settings are not used with sqlite3:
        # 'PASSWORD': os.environ.get('JUNTAGRICO_DATABASE_PASSWORD'), #''junatagrico',
        # 'HOST': os.environ.get('JUNTAGRICO_DATABASE_HOST'), #'localhost', # Empty for localhost through domain sockets or '127.0.0.1' for localhost through TCP.
        # 'PORT': os.environ.get('JUNTAGRICO_DATABASE_PORT', False), #''', # Set to empty string for default.
    }
}

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        # App-directory loading finds SoliLa first. Listing it here as well would
        # load same-name overrides twice when they extend the packaged template.
        'DIRS': [],
        'OPTIONS': {
            'context_processors': [
                'django.contrib.auth.context_processors.auth',
                'django.template.context_processors.debug',
                'django.template.context_processors.i18n',
                'django.template.context_processors.media',
                'django.template.context_processors.static',
                'django.template.context_processors.tz',
                'django.template.context_processors.request',
                'django.contrib.messages.context_processors.messages',
                'juntagrico.context_processors.vocabulary',
            ],
            'loaders': [
                'django.template.loaders.filesystem.Loader',
                'django.template.loaders.app_directories.Loader',
            ],
            'debug': True
        },
    },
]

WSGI_APPLICATION = 'solila.wsgi.application'

LANGUAGE_CODE = 'de'

DJRICHTEXTFIELD_CONFIG = defaults.richtextfield_config(LANGUAGE_CODE)

# Preserve existing job times; convert to Europe/Zurich in a separate step.
USE_TZ = False
TIME_ZONE = 'America/Chicago'

SITE_ID = 1

# If you set this to False, Django will make some optimizations so as not
# to load the internationalization machinery.
USE_I18N = True

DATE_INPUT_FORMATS = ['%d.%m.%Y', ]

AUTHENTICATION_BACKENDS = (
    'juntagrico.util.auth.AuthenticateWithEmail',
    'django.contrib.auth.backends.ModelBackend'
)

MIDDLEWARE = [
    'django.middleware.common.CommonMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'impersonate.middleware.ImpersonateMiddleware',
    'django.contrib.sites.middleware.CurrentSiteMiddleware'
]

EMAIL_BACKEND = 'juntagrico.backends.email.EmailBackend'
EMAIL_HOST = os.environ.get('JUNTAGRICO_EMAIL_HOST')
EMAIL_HOST_USER = os.environ.get('JUNTAGRICO_EMAIL_USER')
EMAIL_HOST_PASSWORD = os.environ.get('JUNTAGRICO_EMAIL_PASSWORD')
EMAIL_PORT = int(os.environ.get('JUNTAGRICO_EMAIL_PORT', '25'))
EMAIL_USE_TLS = os.environ.get('JUNTAGRICO_EMAIL_TLS', 'True') == 'True'
EMAIL_USE_SSL = os.environ.get('JUNTAGRICO_EMAIL_SSL', 'False') == 'True'

FROM_FILTER = {
    'filter_expression': EMAIL_HOST_USER or '.*',
    'replacement_from': EMAIL_HOST_USER or '',
}

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage",
    },
}

WHITELIST_EMAILS = []


def whitelist_email_from_env(var_env_name):
    email = os.environ.get(var_env_name)
    if email:
        WHITELIST_EMAILS.append(email.replace('@gmail.com', r'(\+\S+)?@gmail.com'))


if DEBUG is True:
    for key in os.environ.keys():
        if key.startswith("JUNTAGRICO_EMAIL_WHITELISTED"):
            whitelist_email_from_env(key)

STATIC_ROOT = os.path.join(BASE_DIR, 'static')
STATIC_URL = '/static/'

IMPERSONATE = {
    'REDIRECT_URL': '/my/profile',
    'REQUIRE_SUPERUSER': True,
}

LOGIN_REDIRECT_URL = "/"

"""
    Admin Settings
"""
ADMINS = [
    ('Admin', os.environ.get('JUNTAGRICO_ADMIN_EMAIL')),
    ('Juntagrico', os.environ.get('JUNTAGRICO_DS_EMAIL'))
]
MANAGERS = ADMINS

"""
    File & Storage Settings
"""
ADMIN_MEDIA_PREFIX = STATIC_URL + 'admin/'

MEDIA_ROOT = 'media'

"""
    Crispy Settings
"""
CRISPY_TEMPLATE_PACK = 'bootstrap4'

VOCABULARY = defaults.german(
    account=('Konto', 'Konten', 'n'),
    member_type=('Mitglied', 'Mitglieder', 'n'),
    membership=('Mitgliedschaft', 'Mitgliedschaften', 'f'),
    assignment=('Arbeitseinsatz', 'Arbeitseinsätze', 'm'),
    share=('Anteilschein', 'Anteilscheine', 'm'),
    subscription=('Abo', 'Abos', 'n'),
    co_member=('Mitabonnent', 'Mitabonnenten', 'm'),
    depot=('Depot', 'Depots', 'n'),
    price='Betriebsbeitrag',
)
ORGANISATION_NAME = "SoliLa"
ORGANISATION_NAME_CONFIG = {"type": "Genossenschaft",
                            "gender": "F"}
ORGANISATION_LONG_NAME = "Genossenschaft SoliLa Eulenhof"
ORGANISATION_ADDRESS = {"name": "Genossenschaft SoliLa Eulenhof",
                        "street": "Schaufelgasse",
                        "number": "34a",
                        "zip": "4313",
                        "city": "Möhlin"}
ORGANISATION_PHONE = ''
ORGANISATION_BANK_CONNECTION = {"PC": "0",
                                "IBAN": "CH71 0839 0037 7529 1010 0",
                                "BIC": "",
                                "NAME": "Alternative Bank Schweiz AG, 4601 Olten",
                                "ESR": ""}
CONTACTS = {
    "general": "info@solila-eulenhof.ch"
}
ORGANISATION_WEBSITE = {
    'name': "Solila Eulenhof",
    'url': "https://www.solila.ch"
}
BUSINESS_REGULATIONS = ""
# Declare the statutes once: show them at signup, accept them at membership signup.
# Avoid combining DOCUMENTS with legacy URLs, which 2.1.1 appends on every lookup.
BYLAWS = ""
DOCUMENTS = [
    (
        ('Statuten', 'die Statuten'),
        'https://solila.ch/wordpress/wp-content/uploads/2020/10/Statuten_SoliLa_Genossenschaft.pdf',
        'account-signup membership-signup-accept account subscription',
    ),
]
STYLES = {'static': ['css/solila.css']}
FAVICON = "/static/juntagrico/img/favicono.ico"
FAQ_DOC = ""
EXTRA_SUB_INFO = ""
ACTIVITY_AREA_INFO = ""
SHARE_PRICE = "200"
ENABLE_SHARES = True
REQUIRED_SHARES = 1
MEMBERSHIP = {
    'enable': True,
    'required_shares': 1,
    'cumulative_shares': False,
    'required_on_signup': 'if_no_sub',
    'fee': 0,
    'sync_shares': False,
    'skip_if_optional': False,
}
# Correct 2.1.1's inverted check for existing memberships during Abo signup.
SIGNUP_MANAGER = 'solila.signup.SignupManager'
# Preserve existing activation/deactivation communication practices.
DISABLE_NOTIFICATIONS = [
    'membership_activated',
    'membership_deactivated',
    'subscription_activated',
    'subscription_deactivated',
]
BASE_FEE = ""
CURRENCY = "CHF {}"
ASSIGNMENT_UNIT = "ENTITY"
JOBS_FRONTPAGE = {
    'promoted_types': [],
    'promoted_count': 2,
}
DEPOT_LIST_GENERATION_DAYS = [1, 2, 3, 4, 5, 6, 7]
BILLING = False
BUSINESS_YEAR_START = {"day": 1, "month": 1}
BUSINESS_YEAR_CANCELATION_MONTH = 10
MEMBERSHIP_END_MONTH = 6
IMAGES = {'status_100': '/static/juntagrico/img/status_100.png',
          'status_75': '/static/juntagrico/img/status_75.png',
          'status_50': '/static/juntagrico/img/status_50.png',
          'status_25': '/static/juntagrico/img/status_25.png',
          'status_0': '/static/juntagrico/img/status_0.png',
          'single_full': '/static/juntagrico/img/single_full.png',
          'single_empty': '/static/juntagrico/img/single_empty.png',
          'single_core': '/static/juntagrico/img/single_core.png',
          'core': '/static/juntagrico/img/core.png'}
GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY")

DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

IMPORT_EXPORT_EXPORT_PERMISSION_CODE = 'view'

# The hosting platform sets this flag only for the staging app.
if os.environ.get('JUNTAGRICO_STAGING') == '1':
    ALLOWED_HOSTS.append('solila-staging.juntagrico.science')
    EMAIL_BACKEND = 'django.core.mail.backends.dummy.EmailBackend'
