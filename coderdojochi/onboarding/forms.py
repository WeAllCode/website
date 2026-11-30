from django import forms

from coderdojochi.forms import ZIP_CODE
from coderdojochi.forms import CDCModelForm
from coderdojochi.models import Mentor


class MentorStartForm(CDCModelForm):
    """The one short volunteer step: birthday, phone and zip, all required."""

    birthday = forms.CharField(
        widget=forms.DateInput(
            attrs={"type": "date"},
            format="%Y-%m-%d",
        ),
        required=True,
    )

    # Required so staff can reach volunteers on class day (#896).
    phone = forms.CharField(
        widget=forms.TextInput(
            attrs={"placeholder": ""},
        ),
        label="Phone",
    )

    # A zip code, not a full address, for grant and demographic reporting (#749).
    zip = forms.RegexField(
        regex=ZIP_CODE,
        widget=forms.TextInput(
            attrs={"placeholder": ""},
        ),
        label="Zip Code",
        required=True,
        error_messages={"invalid": "Enter a 5-digit zip code, like 60601."},
    )

    class Meta:
        model = Mentor
        fields = ("birthday", "phone", "zip")
