# ADR-008: Marca do Governo de MT e logo da SEPLAG no protótipo

**Status:** aceito (13/12/2026)
**Decisão:** liderança técnica (Squad Núcleo)
**Proponente:** Squad Experiência, issue #122, implementação na #121 (PR #123)

## Contexto
O design system da #19 dizia que o protótipo "não imita a marca do Governo de MT". O Squad Experiência propôs aplicar o Manual de Marca do Governo de MT (abril/2026), com paleta, tipografia e a logo SEPLAG + Governo de MT (com brasão) no topo da barra lateral. O projeto será apresentado ao Governo de MT.

Existe um risco: as telas pedem CPF e senha. Num deploy público (Streamlit Community Cloud), uma página com o brasão pode ser confundida com um serviço oficial, o que traz risco de imagem e de phishing por imitação.

## Decisão
Opção 1 da #122: usar a marca, sempre acompanhada da faixa de protótipo. Regras:

1. **Escopo só SEPLAG-MT.** O produto se apresenta como "Assistente SEPLAG-MT". Nenhuma tela, título, texto alternativo ou mensagem o apresenta como portal de outro órgão ou do Governo de MT como um todo. A logo usada é a assinatura conjunta, com a SEPLAG em primeiro plano.
2. **Faixa obrigatória.** A logo nunca aparece sem a faixa "Atenção: Protótipo acadêmico — não é canal oficial da SEPLAG-MT.", que fica no topo e no fim de toda página (AC-08).
3. **Só dados fictícios.** O MOCK é recusado com `AMBIENTE=producao`. Nenhum dado pessoal real é pedido em apresentações.
4. **Fonte da marca.** O design system cita a URL oficial do Manual de Marca e a data de acesso. A logo vai embutida (PNG de 30 KB, com texto alternativo), sem depender de servidor externo.
5. **Acessibilidade.** As cores do manual só são usadas em combinações que passam no WCAG AA (conferidas na revisão do PR #123: 12,37:1 a 15,77:1).
6. **Esta decisão substitui** a regra "não imita a marca do Governo de MT" do design system da #19.

## Alternativas
1. **Marca só na apresentação local, com deploy público sem logo:** protege mais contra imitação, mas cria duas versões da interface para manter. Descartada, porque a faixa permanente e os dados fictícios já mitigam o risco.
2. **Só cores e tipografia, sem a logo:** perde a identidade institucional que a apresentação ao Governo de MT pede. Descartada.

## Consequências
- **A favor:** a interface fica alinhada à identidade visual que o público da apresentação reconhece, e as cores do manual passam no AA.
- **Contra:** o risco residual de confusão no deploy público depende da faixa. Por isso, a faixa passa a ser requisito testado: um teste da web deve falhar se a logo for desenhada sem a faixa.
- **Implementação:** PR #123 (#121). As revisões de interface passam a conferir o foco em SEPLAG-MT e a presença da faixa.
