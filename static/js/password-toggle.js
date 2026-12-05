// Adds an eye button to every password box so people can check what they typed.
(function () {
  function addToggle(input) {
    if (input.dataset.toggle === "ready") return;
    input.dataset.toggle = "ready";
    var group = input.parentElement;
    if (!group.classList.contains("input-group")) {
      group = document.createElement("div");
      group.className = "input-group";
      input.parentNode.insertBefore(group, input);
      group.appendChild(input);
    }
    var button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-outline-secondary password-toggle";
    button.setAttribute("aria-label", "Show password");
    button.title = "Show password";
    button.innerHTML = '<i class="bi bi-eye"></i>';
    button.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.innerHTML = show ? '<i class="bi bi-eye-slash"></i>' : '<i class="bi bi-eye"></i>';
      button.title = show ? "Hide password" : "Show password";
      button.setAttribute("aria-label", button.title);
      input.focus();
    });
    group.appendChild(button);
  }
  document.querySelectorAll('input[type="password"]').forEach(addToggle);
})();
