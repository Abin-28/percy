// The setup: shows one step at a time. The server checks everything again when the form is saved.
const form = document.getElementById("setup");
const steps = [...form.querySelectorAll(".step")];
const links = [...document.querySelectorAll(".steps a")];
const tips = [...document.querySelectorAll(".tip")];
const back = document.getElementById("back");  // only there in the first setup
const next = document.getElementById("next");
const isFirstSetup = form.dataset.firstSetup === "yes";
const last = steps.length - 1;
let current = 0;

function show(number) {
  current = number;
  steps.forEach((step, i) => { step.hidden = i !== current; });
  tips.forEach((tip, i) => { tip.hidden = i !== current; });
  links.forEach((link, i) => {
    const isDone = i !== current && (!isFirstSetup || i < current);
    link.classList.toggle("done", isDone);
    link.querySelector(".number").textContent = isDone ? "✓" : i + 1;
    if (i === current) link.setAttribute("aria-current", "step");
    else link.removeAttribute("aria-current");
  });
  if (isFirstSetup) {
    back.hidden = current === 0;
    next.textContent = current === last ? "Save settings" : "Continue";
  }
}

// The browser shows its own message at the first wrong field. Hidden fields do not count.
function isStepValid() {
  const fields = [...steps[current].querySelectorAll("input, textarea")];
  return fields.filter((field) => field.offsetParent).every((field) => field.reportValidity());
}

form.addEventListener("submit", (event) => {
  if (!isStepValid()) {
    event.preventDefault();
  } else if (isFirstSetup && current < last) {
    event.preventDefault();
    show(current + 1);
  }
});

links.forEach((link, i) => link.addEventListener("click", (event) => {
  event.preventDefault();
  if (i < current || isStepValid()) show(i);
}));

if (back) back.addEventListener("click", () => show(current - 1));

// Percy can only arrange meetings if it may use the calendar.
const calendar = form.elements.use_calendar;
const meetings = form.elements.auto_meetings;
if (calendar) {
  calendar.addEventListener("change", () => { if (!calendar.checked) meetings.checked = false; });
  meetings.addEventListener("change", () => { if (meetings.checked) calendar.checked = true; });
}

show(Number(form.dataset.start) - 1);
