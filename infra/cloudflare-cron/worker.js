// Disparo externo dos workflows do GitHub Actions (Cloudflare Workers, Cron Triggers).
//
// O agendamento nativo do GitHub é "melhor esforço": em 09–10/12/2026 ele não disparou ou
// atrasou 17 h. Este Worker chama a API do GitHub nos horários certos. O agendamento do
// GitHub fica como reserva; a coleta é idempotente, então rodar duas vezes não duplica nada.
//
// Configuração no painel do Cloudflare (Workers & Pages → este Worker → Settings):
//   - Variables and Secrets: GITHUB_TOKEN (Secret) = token fine-grained do GitHub,
//     só deste repositório, com permissão "Actions: Read and write".
//   - Triggers → Cron Triggers: "11 9 * * *" e "41 9 * * *" (UTC = 06:11 e 06:41 em Fortaleza).

const REPO = "lianrch/the-game-in-numbers";
const BRANCH = "main";

// Cron (UTC) → workflow que ele dispara. Precisa bater com os Cron Triggers do painel.
const AGENDA = {
  "11 9 * * *": "coleta-diaria.yml",
  "41 9 * * *": "monitor-r2.yml",
};

async function disparar(workflow, env) {
  const resposta = await fetch(
    `https://api.github.com/repos/${REPO}/actions/workflows/${workflow}/dispatches`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "tgin-cron-worker",
      },
      body: JSON.stringify({ ref: BRANCH }),
    },
  );
  // A API responde 204 (sem corpo) quando aceita o disparo.
  if (resposta.status !== 204) {
    throw new Error(`GitHub respondeu ${resposta.status} ao disparar ${workflow}: ${await resposta.text()}`);
  }
  console.log(`disparado: ${workflow}`);
}

export default {
  async scheduled(evento, env, ctx) {
    const workflow = AGENDA[evento.cron];
    if (!workflow) {
      throw new Error(`Cron sem workflow associado: ${evento.cron}`);
    }
    ctx.waitUntil(disparar(workflow, env));
  },

  // Sem página pública: qualquer acesso pelo navegador recebe 404.
  async fetch() {
    return new Response("Not found", { status: 404 });
  },
};
