"""Widget attrs that django-bootstrap3 used to add; the markup is in account/_field.html."""

from django import forms
from django import template
from django.utils.html import strip_tags

register = template.Library()

# Widgets that get the label as their placeholder (bootstrap3's is_widget_with_placeholder).
PLACEHOLDER_WIDGETS = (
    forms.TextInput,
    forms.Textarea,
    forms.NumberInput,
    forms.EmailInput,
    forms.URLInput,
    forms.PasswordInput,
)


@register.filter
def render_widget(field):
    """Render a bound field's widget with a label placeholder and a help-text title."""
    widget = field.field.widget
    attrs = {}
    if (
        field.label
        and isinstance(widget, PLACEHOLDER_WIDGETS)
        and "placeholder" not in widget.attrs
    ):
        attrs["placeholder"] = field.label
    help_text = strip_tags(field.help_text)
    if (
        help_text
        and not isinstance(widget, forms.CheckboxInput)
        and "title" not in widget.attrs
    ):
        attrs["title"] = help_text
    return field.as_widget(attrs=attrs)
