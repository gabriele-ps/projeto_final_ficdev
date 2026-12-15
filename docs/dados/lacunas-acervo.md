# Lacunas do acervo por serviço (#14)

Situação em 15/12/2026, depois da curadoria das fontes ([`curadoria-fontes.md`](curadoria-fontes.md)) e de uma carga completa num banco vazio.

| | Antes (14/12) | Depois (15/12) |
|---|---:|---:|
| Documentos com texto | 100 de 154 | 150 de 160 |
| Trechos confirmados na fonte | 201 de 340 | 305 de 340 |

O total de documentos subiu porque duas fichas que misturavam fontes foram divididas.

**Atenção: o chat usa também os trechos não confirmados.** No MVP, a busca lê os `trecho_literal` dos lotes, com todos os documentos autorizados (`fonte_gemini.py`). Um trecho desta página pode aparecer numa resposta.

## Normas revogadas ou com vigência duvidosa

Continuam no acervo por decisão do Squad Dados (15/12/2026), com a situação `desconhecida`. Só a situação `revogado` tira o trecho das respostas.

| Documento | O que se sabe |
|---|---|
| `SEP06-DOC-008` LC 66/1999 | Revogada pela LC 429/2011, segundo a página da SEFAZ-MT |
| `SEP06-DOC-007` Decreto 952/2021 | Altera o Decreto 658/2020, que teria sido revogado pelo Decreto 550/2023. Falta ler o texto no Diário Oficial |
| `SEP09-DOC-008` Decreto 1.810/2013 | O Decreto 614/2016 passou a tratar do assunto. Revogação expressa não encontrada |

## Resumo por serviço

| Serviço | Trechos confirmados | Lacunas da pesquisa |
|---|---:|---:|
| GERAL Sobre a SEPLAG, canais, LGPD | 33 de 36 | 6 |
| SEP01 Concursos públicos | 21 de 26 | 8 |
| SEP02 Posse em cargo público | 28 de 28 | 6 |
| SEP03 Remuneração | 30 de 34 | 10 |
| SEP04 Holerite | 27 de 30 | 8 |
| SEP05 Rendimentos | 28 de 30 | 8 |
| SEP06 Progressão funcional | 21 de 24 | 7 |
| SEP07 Licenças | 31 de 31 | 7 |
| SEP08 Consignação | 32 de 33 | 7 |
| SEP09 Atualização cadastral | 28 de 35 | 7 |
| SEP10 Andamento de requerimentos | 26 de 33 | 6 |

As lacunas da pesquisa estão descritas no campo `lacunas` de cada lote. O Decreto 1.427/2025, o Decreto 806/2021, os Decretos 511 e 512/2020, a IN 15/2022/SEPLAG e a LAI saíram da lista, porque o texto completo agora tem fonte. Falta extrair deles trechos novos.

**Ordem dos recursos (pedido de informação):** o Decreto 806/2021, art. 25, leva o recurso direto ao Secretário-Controlador Geral. `SEP10-FATO-026` (MTPar) e `GERAL-FATO-029` citam antes a autoridade do órgão. O curador precisa confirmar qual vale.

## Trechos a conferir (35)

**Sem texto:** a página não pode ser lida pelo pipeline. **Não encontrado:** a página abriu, mas o trecho não está nela com as mesmas palavras. Isso não prova que a informação esteja errada.

| Trecho | Documento | Motivo | Afirmação |
|---|---|---|---|
| GERAL-FATO-011 | GERAL-DOC-003 | Não encontrado | Os serviços estaduais catalogados estão disponíveis no aplicativo MT Cidadão e na Carta de Serviços de Mato Grosso. |
| GERAL-FATO-026 | GERAL-DOC-008 | Não encontrado | Estão dispensados do Recadastramento 2026 da SEPLAG-MT os servidores que ingressarem a partir da data de início do recadastramento, os aposentados... |
| GERAL-FATO-029 | GERAL-DOC-009 | Não encontrado | Em caso de negativa de pedido de acesso à informação (LAI), o requerente pode interpor recurso sucessivamente à autoridade do órgão ou entidade,... |
| SEP01-FATO-002 | SEP01-DOC-001 | Não encontrado | A Constituição Estadual prevê o ingresso nas carreiras mediante concurso público de provas e títulos, assegurado regime jurídico único. |
| SEP01-FATO-003 | SEP01-DOC-002 | Não encontrado | Alteração à Lei Complementar nº 04/1990 instituiu a exigência de exame toxicológico aos servidores públicos do Estado de Mato Grosso. |
| SEP01-FATO-004 | SEP01-DOC-002 | Não encontrado | O prazo para a posse em cargo público estatutário no Estado de Mato Grosso é de 30 dias. |
| SEP01-FATO-005 | SEP01-DOC-002 | Não encontrado | Durante o estágio probatório, o servidor somente pode usufruir das licenças e afastamentos previstos nos incisos I a VI do art. 103 da LC nº 04/1990. |
| SEP01-FATO-025 | SEP01-DOC-013 | Sem texto | O serviço digital 'Tomar Posse no Cargo Efetivo' está disponível no portal oficial do Governo de Mato Grosso... |
| SEP03-FATO-012 | SEP03-DOC-002 | Sem texto | Aposentados, pensionistas e quem ingressar após o início do recadastramento estão dispensados do Recadastramento 2026 da SEPLAG; o de aposentados... |
| SEP03-FATO-013 | SEP03-DOC-002 | Sem texto | No Recadastramento 2026, o servidor entra com a matrícula funcional e a mesma senha do Portal do Servidor. |
| SEP03-FATO-018 | SEP03-DOC-005 | Não encontrado | O registro da Lei nº 8.278/2004 traz uma anotação '(Declarada' incompleta; a situação jurídica da lei precisa ser confirmada. |
| SEP03-FATO-028 | SEP03-DOC-012 | Não encontrado | A transparência ativa do Estado é feita no portal transparencia.mt.gov.br e a passiva, por pedido no e-SIC. |
| SEP04-FATO-014 | SEP04-DOC-003 | Sem texto | A tela inicial do novo Portal do Servidor solicita usuário e senha de acesso e oferece as opções 'Entrar no sistema', 'Esqueci a minha senha' e... |
| SEP04-FATO-015 | SEP04-DOC-004 | Sem texto | O servidor público utiliza como usuário sua matrícula funcional e a mesma senha cadastrada para o Portal do Servidor também no Portal de... |
| SEP04-FATO-016 | SEP04-DOC-004 | Sem texto | O recadastramento de aposentados e pensionistas é de responsabilidade do Mato Grosso Previdência (MTPrev). |
| SEP05-FATO-011 | SEP05-DOC-003 | Não encontrado | A sede da SEPLAG-MT localiza-se no Centro Político Administrativo, Bloco III, Rua C, CEP 78049-005, Cuiabá - MT. |
| SEP05-FATO-014 | SEP05-DOC-004 | Sem texto | Material institucional legado de gestão de pessoas menciona o acesso ao comprovante por meio da opção 'COMPROVANTE DE RENDIMENTOS'. |
| SEP06-FATO-001 | SEP06-DOC-001 | Não encontrado | No repositório oficial EGProcessos da SEPLAG-MT, o macroprocesso 11 (Gestão do Enquadramento na Carreira) abrange os processos 11.4 Estabilidade,... |
| SEP06-FATO-013 | SEP06-DOC-007 | Sem texto | O Art. 9º-A introduzido pelo Decreto nº 952/2021 ao Decreto nº 658/2020 determinou prioridade de análise para processos administrativos... |
| SEP06-FATO-014 | SEP06-DOC-008 | Sem texto | Na carreira de Técnico Regulador (LC nº 66/1999), a progressão vertical (mudança de Nível) obedece à avaliação de desempenho, com interstício de 3... |
| SEP08-FATO-029 | SEP08-DOC-011 | Não encontrado | Pelo Estatuto dos Servidores Públicos Civis de Mato Grosso (LC nº 04/1990), o desconto compulsório em folha decorrente de indenização ao Erário... |
| SEP09-FATO-001 | SEP09-DOC-001 | Sem texto | O Portal de Recadastramento da SEPLAG-MT encontra-se identificado para o ciclo do Recadastramento 2026. |
| SEP09-FATO-002 | SEP09-DOC-001 | Sem texto | Quem ainda não possui usuário e senha no Portal de Recadastramento deve clicar na opção ESQUECI MINHA SENHA para ativar o acesso. |
| SEP09-FATO-003 | SEP09-DOC-001 | Sem texto | Estão dispensados do recadastramento de 2026 na SEPLAG-MT os servidores que ingressarem a partir da data de início do recadastramento, os... |
| SEP09-FATO-004 | SEP09-DOC-001 | Sem texto | O recadastramento de aposentados e pensionistas é de responsabilidade do Mato Grosso Previdência (MTPrev), e não da SEPLAG-MT. |
| SEP09-FATO-016 | SEP09-DOC-006 | Não encontrado | Existe registro oficial da Instrução Normativa - SEPLAG/MT nº 7/2026 tratando de Atualização Cadastral Periódica no índice legislativo estadual. |
| SEP09-FATO-018 | SEP09-DOC-008 | Sem texto | Em decreto estadual histórico sobre Atualização Cadastral Anual, a obrigatoriedade estende-se também aos servidores públicos ativos cedidos,... |
| SEP09-FATO-029 | SEP09-DOC-012 | Não encontrado | De acordo com notícia oficial divulgada em 28/11/2026 na intranet estadual, servidores públicos de Mato Grosso têm até 30 de dezembro de 2026 para... |
| SEP10-FATO-003 | SEP10-DOC-001 | Não encontrado | O Estado de Mato Grosso mantém o Sistema de Protocolo do Estado de Mato Grosso sob domínio da SEPLAG-MT, com módulo de consulta pública e tela de... |
| SEP10-FATO-004 | SEP10-DOC-001 | Não encontrado | No formulário de logon do Sistema de Protocolo do Estado de Mato Grosso, todos os campos sinalizados com asterisco (*) são de preenchimento... |
| SEP10-FATO-005 | SEP10-DOC-002 | Não encontrado | O SIGADOC é o Sistema Integrado da Gestão Administrativa Documental adotado pelo Poder Executivo de Mato Grosso para a produção e gestão de... |
| SEP10-FATO-007 | SEP10-DOC-002 | Não encontrado | O acesso ao sistema SIGADOC também é disponibilizado pelo endereço http://sigadoc.mt.gov.br. |
| SEP10-FATO-008 | SEP10-DOC-002 | Não encontrado | A Mesa Virtual do SIGADOC para acesso via smartphone está disponível no endereço https://www.sigadoc.mt.gov.br/siga-le/. |
| SEP10-FATO-029 | SEP10-DOC-011 | Não encontrado | A Lei Estadual nº 7.692, de 1º de julho de 2002, regula o processo administrativo no âmbito da Administração Pública Estadual de Mato Grosso. |
| SEP10-FATO-031 | SEP10-DOC-013 | Sem texto | A consulta de requerimentos previdenciários é de competência do Mato Grosso Previdência (MTPrev), mediante sistema próprio que solicita CPF e... |

**Prioridade:** `SEP01-FATO-004` (prazo de posse) e `GERAL-FATO-029` (recurso de pedido de informação), porque tratam de prazo ou direito, e os quatro fatos de `SEP09-DOC-001` (recadastramento de 2026), que podem ser conferidos abrindo a página no navegador.

## Pedido de complemento da pesquisa

Para rodar no Gemini com o formato de [`gemini-pesquisa-fontes.md`](../prompts/gemini-pesquisa-fontes.md):

```text
Localize em fonte oficial o texto integral e atualizado dos itens abaixo. Para cada um, informe o link
direto, a situação de vigência e os trechos literais. Se não encontrar, registre em "lacunas".

1. LC estadual 04/1990 (Estatuto): posse e prazo (SEP01, SEP02), licenças (SEP07), descontos em
   folha (SEP04, SEP08) e progressão (SEP06).
2. Regimento Interno vigente da SEPLAG-MT e LC 612/2019 consolidada (GERAL, SEP03, SEP04, SEP05).
3. INs 008/2025/SEPLAG e 7/2026/SEPLAG e o Manual do Recadastramento 2026 (SEP09).
4. Lei 12.933/2025 e Decreto 1.630/2025, sobre consignados (SEP08).
5. Decreto 1.303/2022 e IN 019/2023/SEPLAG, sobre avaliação de desempenho (SEP06).
6. Manual do SIGADOC e regras de consulta externa (SEP10).
7. Vigência do Decreto 952/2021 e do Decreto 1.810/2013.
```
