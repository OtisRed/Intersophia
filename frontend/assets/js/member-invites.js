for (const button of document.querySelectorAll("#copy-invite, [data-copy-invite]")) {
  button.addEventListener("click", async () => {
    const field = document.getElementById(button.dataset.copyInvite ?? "invite-link");
    const status = document.getElementById("copy-result");
    try {
      await navigator.clipboard.writeText(field.value);
      status.textContent = "Skopiowano.";
    } catch {
      field.focus();
      field.select();
      status.textContent = "Skopiuj zaznaczony tekst.";
    }
  });
}
