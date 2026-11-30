// Intentional client-side risks.
function show(comment) {
  document.getElementById("c").innerHTML = comment;
}

function legacy(html) {
  document.write(html);
}

function run(code) {
  return eval(code);
}

function remember(token) {
  localStorage.setItem("authToken", token);
}

function safe(comment) {
  document.getElementById("c").textContent = comment;
  document.getElementById("d").innerHTML = "<b>Static</b>";
  localStorage.setItem("theme", "dark");
}
