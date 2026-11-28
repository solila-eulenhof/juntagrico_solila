from juntagrico.views.create_subscription import SelectSharesView as JuntagricoSelectSharesView

from solila.forms import ShareOrderForm


class SelectSharesView(JuntagricoSelectSharesView):
    form_class = ShareOrderForm
