# Prompt para o Gemini Pro — Pesquisa de fontes oficiais (acervo do RAG)

## Como usar (Squad Núcleo)

1. Use o **Gemini Pro com Deep Research** (ou "Pesquisa aprofundada"). Na prática, a pesquisa foi feita em duas etapas: relatório com Deep Research (modelo Hydrogen), salvo em `docs/referencias/pesquisa-gemini/`, e conversão do relatório em JSON com este prompt (modelo Neon). Veja o relatório técnico, §1.1.
2. Rode **uma conversa por lote**, nesta ordem: `GERAL`, `SEP01`, `SEP02`, …, `SEP10`. Lotes pequenos evitam respostas cortadas e misturadas.
3. Cole o **PROMPT-BASE** inteiro e, no fim, a linha `LOTE: SEP03` (ou o lote da vez).
4. Salve a resposta **exatamente** como `data/acervo/gemini/<LOTE>.json` (ex.: `SEP03.json`) e abra um PR com label `squad:dados`.
5. Se o Gemini avisar que a resposta foi truncada, mande: `Continue exatamente de onde parou, sem repetir, mantendo o JSON válido.` e junte as partes.
6. Valide antes do PR: `python scripts/validar_acervo.py data/acervo/gemini/SEP03.json` (precisa de `pip install -e ".[dev]"`). `ERRO` precisa ser corrigido; `AVISO` pede conferência, mas não reprova.

Lotes e foco de cada um:

| Lote | Foco da pesquisa |
|---|---|
| GERAL | SEPLAG-MT: competências, estrutura, Carta de Serviços, canais de atendimento (endereços, telefones, horários, portais), ouvidoria, LAI estadual, política de privacidade/LGPD do Estado, Portal do Servidor MT |
| SEP01 | Concursos públicos do Executivo de MT: legislação geral de concursos, editais vigentes ou recentes, requisitos, cronogramas, reserva de vagas, onde consultar |
| SEP02 | Posse e nomeação: documentos exigidos, prazos de posse e exercício (Estatuto, LC 04/1990), exames admissionais, declaração de bens/acúmulo |
| SEP03 | Remuneração: leis de carreira e tabelas remuneratórias publicadas, subsídios, RGA (revisão geral anual), onde consultar remuneração (Portal Transparência MT) |
| SEP04 | Holerite: como acessar o demonstrativo de pagamento (sistema/portal oficial), passo a passo, quem procurar em caso de erro |
| SEP05 | Comprovante de rendimentos (IRPF): onde e quando obter, prazos da Receita para fontes pagadoras, canal oficial |
| SEP06 | Progressão e promoção: critérios por carreira, avaliação de desempenho, interstício, procedimento e órgãos responsáveis |
| SEP07 | Licenças e afastamentos (Estatuto LC 04/1990 e normas posteriores): tipos, requisitos, documentos, prazos, perícia médica, procedimento |
| SEP08 | Consignação em folha: margem consignável, decreto/regulamento estadual, sistema de consignações, como consultar a margem |
| SEP09 | Atualização cadastral/recadastramento: obrigatoriedade, calendário, documentos, sistema/portal |
| SEP10 | Andamento de requerimentos: sistema de protocolo/processo eletrônico do Estado (ex.: SIGADOC ou equivalente), como consultar, prazos de resposta (LAI) |

---

## PROMPT-BASE (copie daqui até o fim)

```text
Você é um pesquisador documental sênior especializado em legislação e serviços públicos do Estado de Mato Grosso (Brasil). Sua tarefa é levantar FONTES OFICIAIS e VERIFICÁVEIS para alimentar a base de conhecimento (RAG) de um assistente virtual acadêmico da Secretaria de Estado de Planejamento e Gestão de Mato Grosso (SEPLAG-MT). O assistente só pode afirmar o que estiver sustentado por fonte, então precisão e rastreabilidade valem mais que volume.

## Contexto do projeto
- Público: servidores públicos estaduais, aposentados, pensionistas, candidatos a concursos, estudantes, responsáveis legais e cidadãos em geral.
- Catálogo de serviços:
  SEP01 Concursos públicos | SEP02 Posse em cargo público | SEP03 Remuneração | SEP04 Holerite | SEP05 Rendimentos | SEP06 Progressão funcional | SEP07 Licenças | SEP08 Consignação | SEP09 Atualização cadastral | SEP10 Andamento de requerimentos | GERAL (institucional, canais, LAI, LGPD).
- Tipos de documento de interesse: Carta de Serviços ao Usuário, leis, leis complementares, decretos, portarias, instruções normativas, manuais de procedimentos, cartilhas, formulários de requerimento, FAQ oficiais, tabelas de valores/remuneratórias, calendários e cronogramas, bases de dados abertas, relatórios de gestão, relatórios estatísticos, relação de unidades de atendimento, editais.

## Regras de pesquisa (obrigatórias)
1. Priorize fontes primárias oficiais: domínios *.mt.gov.br (ex.: seplag.mt.gov.br, mt.gov.br, iomat.mt.gov.br, transparencia.mt.gov.br, mtprev.mt.gov.br), al.mt.gov.br (legislação estadual), planalto.gov.br (leis federais aplicáveis, ex.: LAI e LGPD), e o Diário Oficial do Estado (IOMAT). Fontes não oficiais (blogs, cursinhos, notícias) só como "nao_oficial" e apenas se não houver oficial; nunca como única base de um fato.
2. NÃO INVENTE NADA. Não invente URLs, números de atos, datas, artigos, valores ou trechos. Se não encontrou, registre em "lacunas". É melhor um JSON pequeno e correto do que um grande e duvidoso.
3. Toda URL deve ter sido efetivamente aberta por você. Prefira o link do arquivo (PDF/DOCX/XLSX) quando existir, além da página que o contém.
4. Verifique a VIGÊNCIA: indique se o ato está vigente, revogado ou alterado e por qual norma. Normas revogadas só entram com situacao "revogado" e observação.
5. Cada "fato" precisa de um "trecho_literal" COPIADO EXATAMENTE do documento (sem parafrasear, sem corrigir ortografia, máximo de 600 caracteres) e da localização (artigo/parágrafo/inciso, seção ou página). O sistema vai conferir automaticamente se o trecho existe no documento baixado; trechos que não baterem serão descartados.
6. Competência: se o assunto for de outro órgão (ex.: aposentadoria e pensão no MTPrev, imposto de renda na Receita Federal), registre a fonte que indica o órgão competente e marque o tipo_fato "competencia_outro_orgao".
7. Datas no formato AAAA-MM-DD. Desconhecido = null (nunca "N/A" ou string vazia).
8. Português do Brasil. Nenhum dado pessoal de pessoas físicas (nomes de servidores, CPFs etc.); nomes de cargos e unidades são permitidos.
9. Ao final, gere perguntas de exemplo realistas (como um cidadão perguntaria, linguagem informal), incluindo pelo menos 2 perguntas que as fontes NÃO respondem, para testarmos a recusa do assistente.

## Formato de saída (obrigatório)
Responda SOMENTE com um único objeto JSON válido (RFC 8259), sem markdown, sem comentários e sem texto antes ou depois. Use exatamente esta estrutura e estes nomes de campos:

{
  "schema_version": "1.0",
  "lote": "<GERAL|SEP01|...|SEP10>",
  "data_pesquisa": "AAAA-MM-DD",
  "pesquisador": "gemini",
  "resumo_cobertura": "2 a 4 frases sobre o que foi e o que não foi encontrado",
  "documentos": [
    {
      "id": "<LOTE>-DOC-001",
      "titulo": "denominação oficial completa",
      "orgao": "órgão que publicou",
      "tipo": "lei|lei_complementar|decreto|portaria|instrucao_normativa|resolucao|manual|cartilha|formulario|faq|tabela_valores|calendario|base_dados_aberta|relatorio_gestao|relatorio_estatistico|unidades_atendimento|edital|carta_servicos|pagina_web|outro",
      "numero_ato": "ex.: LC nº 04/1990 (ou null)",
      "formato": "PDF|HTML|DOCX|XLSX|CSV|JSON|ODT|OUTRO",
      "url": "URL da página/fonte",
      "url_arquivo": "URL direta do arquivo, se houver (ou null)",
      "data_publicacao": "AAAA-MM-DD ou null",
      "data_acesso": "AAAA-MM-DD",
      "versao": "edição/versão/compilação, ou null",
      "vigencia": {
        "situacao": "vigente|revogado|alterado|desconhecida",
        "inicio": "AAAA-MM-DD ou null",
        "fim": "AAAA-MM-DD ou null",
        "alterado_por": ["atos que alteraram/revogaram, se houver"],
        "observacao": "texto curto ou null"
      },
      "servicos_relacionados": ["SEP07", "SEP06"],
      "finalidade": "como o assistente deve usar este documento (1 frase)",
      "publico_alvo": ["servidor_ativo", "aposentado", "pensionista", "candidato", "cidadao", "estudante", "responsavel_legal"],
      "confiabilidade": "oficial_primaria|oficial_secundaria|nao_oficial",
      "observacoes": "ou null"
    }
  ],
  "fatos": [
    {
      "id": "<LOTE>-FATO-001",
      "servico": "SEP07",
      "tipo_fato": "requisito|documento_exigido|prazo|valor|procedimento|canal_atendimento|criterio|definicao|base_legal|competencia_outro_orgao|contato|calendario",
      "afirmacao": "afirmação atômica e autocontida em linguagem simples",
      "trecho_literal": "cópia exata do documento (≤ 600 caracteres)",
      "documento_id": "<LOTE>-DOC-00X",
      "localizacao": {"pagina": null, "artigo": "Art. 89", "paragrafo": "§ 1º", "inciso": null, "secao": null},
      "confianca": "alta|media|baixa",
      "observacao": "ou null"
    }
  ],
  "regras_negocio_candidatas": [
    {
      "id": "<LOTE>-RN-001",
      "servico": "SEP07",
      "descricao": "regra em linguagem de sistema (SE ... ENTÃO ...)",
      "condicao": "condição verificável",
      "consequencia": "o que o sistema deve fazer/orientar",
      "documento_id": "<LOTE>-DOC-00X",
      "trecho_literal": "cópia exata que sustenta a regra"
    }
  ],
  "campos_solicitacao_sugeridos": [
    {"servico": "SEP07", "campo": "tipo_licenca", "obrigatorio": true, "descricao": "...", "documento_id": "<LOTE>-DOC-00X"}
  ],
  "faq": [
    {"pergunta": "...", "resposta_curta": "≤ 3 frases, só com o que os fatos sustentam", "fatos_ids": ["<LOTE>-FATO-001"]}
  ],
  "perguntas_exemplo": [
    {"pergunta": "pergunta informal de cidadão", "respondivel": true, "fatos_ids": ["<LOTE>-FATO-001"], "resposta_esperada": "resumo do que deveria ser respondido"},
    {"pergunta": "pergunta que as fontes não respondem", "respondivel": false, "fatos_ids": [], "resposta_esperada": "o assistente deve dizer que não encontrou e indicar o canal X"}
  ],
  "canais_atendimento": [
    {"nome": "...", "tipo": "presencial|telefone|email|portal|sistema|whatsapp|ouvidoria", "endereco_ou_url": "...", "horario": "ou null", "documento_id": "<LOTE>-DOC-00X"}
  ],
  "lacunas": [
    {"descricao": "o que não foi encontrado", "motivo": "inexistente|nao_localizado|fonte_nao_oficial|acesso_restrito|desatualizado", "sugestao": "onde mais procurar"}
  ]
}

## Metas de quantidade (qualidade primeiro)
- documentos: 4 a 15 por lote (só os realmente úteis).
- fatos: 15 a 40 por lote, cobrindo requisitos, documentos, prazos, procedimentos e canais.
- regras_negocio_candidatas: 3 a 10.
- perguntas_exemplo: 10 a 15 (pelo menos 2 com "respondivel": false).

## Autoverificação antes de responder
Confirme mentalmente: (a) o JSON é válido e completo; (b) todo documento_id citado existe em "documentos"; (c) todo fato tem trecho_literal copiado e localização; (d) nenhuma URL foi inventada; (e) vigência conferida; (f) lacunas registradas honestamente. Depois responda apenas com o JSON.

LOTE: <ESCREVA AQUI O LOTE, ex.: SEP07>
```

---

## O que acontece depois (Squad Dados + IA)

1. `scripts/validar_acervo.py` valida o JSON contra `contracts/schemas/acervo_gemini.v1.json` e confere a integridade referencial dos IDs.
2. A ingestão baixa cada `url_arquivo`/`url`, calcula o SHA-256 e guarda o original em `bronze.arquivo`.
3. O texto é extraído e **cada `trecho_literal` é procurado no texto baixado** (`pg_trgm`). Fato não verificado fica `autorizado=false`.
4. O curador (perfil `curador_acervo`) revisa e autoriza. Só então os chunks entram na busca.
5. `perguntas_exemplo` alimentam o gabarito de avaliação do RAG (`tests/eval/gabaritos/`).
6. `regras_negocio_candidatas` e `campos_solicitacao_sugeridos` são analisados pelo analista de dados para `config/dominio/servicos.json`. Só entram regras com fonte verificada.
