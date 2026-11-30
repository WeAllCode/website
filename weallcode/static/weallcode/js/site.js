// Site-wide behaviour for the public base (weallcode/_base.html).
// One ES module with no imports: ManifestFilesMixin doesn't rewrite import paths.
// The mobile nav needs no script: it is a native popover (popovertarget).

// "See more" reveal: <button data-reveal-target="id" aria-controls="id" aria-expanded="false">
// controls a wrapper with hidden="until-found". Clicking, or Find-in-page matching inside it
// (beforematch), shows the content, marks the button expanded and hides the button's wrapper.
function revealed(target) {
  for (const button of document.querySelectorAll("[data-reveal-target]")) {
    if (button.dataset.revealTarget !== target.id) continue;
    button.setAttribute("aria-expanded", "true");
    if (button.parentElement) button.parentElement.hidden = true;
  }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-reveal-target]");
  if (!button) return;
  const target = document.getElementById(button.dataset.revealTarget);
  if (!target) return;
  target.hidden = false;
  revealed(target);
  // The button just hid itself, so keep focus near where it was.
  target.tabIndex = -1;
  target.focus({ preventScroll: true });
});

// beforematch bubbles, so one listener covers every until-found region.
document.addEventListener("beforematch", (event) => {
  if (event.target instanceof HTMLElement && event.target.id) revealed(event.target);
});

// Hints: <a|button interestfor="id"> + <div popover="hint" id="id">. Chrome opens them
// natively. Safari and Firefox have no interestfor (#859), so open them here on hover,
// focus and tap, and close them on leave, blur, Escape or a tap elsewhere.
if (!("interestForElement" in HTMLButtonElement.prototype)) {
  let open = null; // { trigger, hint }
  let closeTimer = 0;

  const pair = (node) => {
    const trigger = node?.closest?.("[interestfor]");
    const hint = trigger && document.getElementById(trigger.getAttribute("interestfor"));
    return hint?.hasAttribute("popover") ? { trigger, hint } : null;
  };
  const inside = (node) => open && (open.trigger.contains(node) || open.hint.contains(node));

  const hide = () => {
    clearTimeout(closeTimer);
    if (open?.hint.matches(":popover-open")) open.hint.hidePopover();
    open = null;
  };
  const show = (next) => {
    clearTimeout(closeTimer);
    if (next.hint.matches(":popover-open")) {
      open = next;
      return;
    }
    hide();
    // No implicit anchor without interestfor: name one so position-area tethers the hint.
    const name = `--hint-${next.hint.id}`;
    next.trigger.style.setProperty("anchor-name", name);
    next.hint.style.setProperty("position-anchor", name);
    next.hint.showPopover();
    open = next;
  };
  // A short delay lets the pointer cross the gap onto the hint (WCAG 1.4.13 hoverable).
  const hideSoon = () => {
    clearTimeout(closeTimer);
    closeTimer = setTimeout(hide, 300);
  };

  document.addEventListener("pointerover", (event) => {
    if (event.pointerType === "touch") return;
    const next = pair(event.target);
    if (next) show(next);
    else if (inside(event.target)) clearTimeout(closeTimer);
  });
  document.addEventListener("pointerout", (event) => {
    if (event.pointerType === "touch" || !open) return;
    if (inside(event.target) && !inside(event.relatedTarget)) hideSoon();
  });
  document.addEventListener("pointerdown", (event) => {
    if (!inside(event.target)) hide();
  });
  // A tap (or a click) on the trigger: light dismiss of popover="hint" treats the
  // trigger as outside the hint and closes it on pointerup, so (re)open it on click.
  document.addEventListener("click", (event) => {
    const next = pair(event.target);
    if (next) show(next);
  });
  document.addEventListener("focusin", (event) => {
    const next = pair(event.target);
    if (next) show(next);
  });
  document.addEventListener("focusout", (event) => {
    if (open && !inside(event.relatedTarget)) hideSoon();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && open) hide();
  });
  // Light dismiss or another popover can close it without us.
  document.addEventListener(
    "toggle",
    (event) => {
      if (event.newState === "closed" && event.target === open?.hint) open = null;
    },
    true,
  );
}
