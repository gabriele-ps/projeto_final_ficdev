# Classificação, extração estruturada e DicionarioResposta (#58): RF03, RF10

Código: `src/seplag_ia/ia/solicitacao/`. Contrato de saída: `DicionarioResposta` v1 (`dominio/contratos.py`, #94). Ferramentas de `docs/ia/ferramentas.md`: T6 (classificação), `extrair_campos`, T7 (verificações e pendências) e T8 (dicionário e minuta).

## Fluxo de `gerar_dicionario(EntradaDicionario, cliente)`

1. **Campos com origem (sem LLM):** expressões regulares do projeto `seplag-inteligente` (matrícula, mês de referência, ano-calendário, tipo de licença, consignatária, número do processo, concurso). A prioridade é formulário > anexos estruturados (JSON/CSV/XLSX) > texto livre. Cada `ValorExtraido` leva a `Origem` (`arquivo_id` = `anexo_id`, página, linha, célula e trecho **mascarado**). O que não é achado fica de fora, sem inventar.
2. **Classificação com confiança:** pelo LLM (`classificacao_solicitacao@0.1.0`, saída estruturada, texto delimitado e mascarado). Se o LLM falhar ou não houver cliente, usa palavras-chave (confiança = fatia de pontos do serviço vencedor). A categoria continua sendo o serviço informado. Uma divergência com confiança ≥ 0,6 vira o alerta `classificacao_divergente`.
3. **Verificações e pendências (código, sem LLM):** cada campo esperado gera `RN02:<campo>` como `atende` ou `nao_atende`. Campo ausente gera `CAMPO_AUSENTE`. Anexo com erro de extração gera `DOC_ILEGIVEL` + o alerta `anexo_ilegivel`. Descrição curta sem anexo legível gera `DESCRICAO_INSUFICIENTE`. Os anexos obrigatórios ficam `nao_verificado` (conferência pelo revisor).
4. **Resultado proposto:** com pendência → `complementacao_necessaria`; sem pendência e com fonte vigente → `orientacao_fornecida`; sem fonte vigente → `encaminhar_humano` + `FUNDAMENTACAO_INSUFICIENTE` (interna, nunca publicada).
5. **Minuta individual:** pelo LLM (`minuta_individual@0.1.0`), só com as fontes recebidas (`TrechoAcervo`). Uma minuta que cite `[n]` inexistente é descartada. Sem LLM, sem fonte ou em caso de falha, usa um modelo determinístico em linguagem simples.
6. **Saída:** `DicionarioResposta` validado, `versao = 1`, `situacao = aguardando_revisao`, `execucao` consolidada das chamadas de LLM. Quem aprova é o revisor humano.

## Campos esperados

O catálogo (`config/dominio/servicos.json`) prevalece quando traz `campos_obrigatorios`. Hoje o catálogo traz os mesmos campos nos serviços com solicitação formal, marcados como simulação (#44). O Workflow ainda não os recebe: valem os `CAMPOS_ESPERADOS` de `ia/solicitacao/regras.py`, que são **parâmetro interno da simulação**, sem fonte legal.
