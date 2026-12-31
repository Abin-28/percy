// The "Copy address" button on the guide pages.
const copyButton = document.getElementById("copy");

copyButton.addEventListener("click", async () => {
  const address = document.getElementById("address");
  try {
    await navigator.clipboard.writeText(address.textContent);
    copyButton.textContent = "Copied";
  } catch {  // the browser does not allow copying: select the text instead
    getSelection().selectAllChildren(address);
    copyButton.textContent = "Press Ctrl+C";
  }
});
