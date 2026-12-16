async function enviarFormulario(formulario) {
  const status = formulario.querySelector("[role='status']");
  const botao = formulario.querySelector("button[type='submit']");
  const dados = Object.fromEntries(new FormData(formulario));

  botao.disabled = true;
  status.textContent = "Aguarde…";

  try {
    const resposta = await fetch(formulario.dataset.endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(dados),
    });

    const resultado = await resposta.json();

    if (!resposta.ok) {
      status.textContent = resultado.erro || "Não foi possível concluir a operação.";
      return;
    }

    window.location.assign(resultado.destino);
  } catch {
    status.textContent = "Não foi possível concluir a solicitação. Tente novamente.";
  } finally {
    botao.disabled = false;
  }
}

document.querySelectorAll("form[data-endpoint]").forEach((formulario) => {
  formulario.addEventListener("submit", (evento) => {
    evento.preventDefault();
    enviarFormulario(formulario);
  });
});