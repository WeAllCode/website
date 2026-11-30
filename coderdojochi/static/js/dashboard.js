// Behaviour for the staff dashboard (dashboard/_admin_base.html).
// One ES module with no imports: ManifestFilesMixin doesn't rewrite import paths.
// The navbar needs no script: it is a native popover (popovertarget).

// Show/Hide: <button type="button" data-disclose="id" aria-controls="id" aria-expanded="false">
// toggles the hidden attribute on #id and keeps aria-expanded in step.
document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-disclose]");
  const target = button && document.getElementById(button.dataset.disclose);
  if (!target) return;
  target.hidden = !target.hidden;
  button.setAttribute("aria-expanded", String(!target.hidden));
});
