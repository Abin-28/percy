// A small time picker without scrolling. Exact minutes can still be typed into the field.
// Phones keep their own picker.
const picker = document.createElement("div");
picker.className = "picker";
picker.hidden = true;
document.body.append(picker);
let field = null;

function addButtons(title, values, choose) {
  const group = document.createElement("div");
  values.forEach((value) => {
    const button = document.createElement("button");
    button.type = "button";
    button.tabIndex = -1;  // with the keyboard, typing the time is faster
    button.textContent = value;
    button.addEventListener("click", () => choose(value));
    group.append(button);
  });
  picker.append(title, group);
}

function setTime(hour, minute) {
  field.value = `${hour}:${minute}`;
  markChosen();
}

function markChosen() {
  const [hours, minutes] = picker.querySelectorAll("div");
  const [hour, minute] = field.value.split(":");
  [...hours.children].forEach((button) => button.classList.toggle("chosen", button.textContent === hour));
  [...minutes.children].forEach((button) => button.classList.toggle("chosen", button.textContent === minute));
}

function open(input) {
  field = input;
  picker.hidden = false;
  markChosen();
  const place = field.getBoundingClientRect();
  const isRoomBelow = place.bottom + picker.offsetHeight + 8 < innerHeight;
  const top = isRoomBelow ? place.bottom + 8 : Math.max(8, place.top - picker.offsetHeight - 8);
  picker.style.top = `${top + scrollY}px`;
  picker.style.left = `${Math.min(place.left, innerWidth - picker.offsetWidth - 16)}px`;
}

const twoDigits = (number) => String(number).padStart(2, "0");
const allHours = Array.from({ length: 24 }, (_, hour) => twoDigits(hour));

addButtons("Hour", allHours, (hour) => setTime(hour, field.value.slice(3) || "00"));
addButtons("Minute", ["00", "15", "30", "45"], (minute) => {
  setTime(field.value.slice(0, 2) || "00", minute);
  picker.hidden = true;
});
addButtons("", ["Clear", "Done"], (action) => {
  if (action === "Clear") field.value = "";
  picker.hidden = true;
});

picker.addEventListener("mousedown", (event) => event.preventDefault());  // the field keeps the focus
if (matchMedia("(pointer: fine)").matches) {
  document.querySelectorAll('input[type="time"]').forEach((input) => {
    input.classList.add("with-picker");
    input.addEventListener("click", () => open(input));
    input.addEventListener("input", () => { if (field === input) markChosen(); });
    input.addEventListener("blur", () => { picker.hidden = true; });
  });
}
