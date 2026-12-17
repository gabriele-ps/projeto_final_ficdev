# Curadoria do acervo: links trocados (#14)

**Aplicada em 15/12/2026**, com aprovação do Squad Dados: grupos A, B e D. Nenhum documento dos grupos C e E foi retirado. Resultado e pendências em [`lacunas-acervo.md`](lacunas-acervo.md).

Nas tabelas, "link atual" é o que valia antes da troca. Nas fichas do portal, nas perguntas frequentes e no e-GProcessos, o link novo está em `url_arquivo` (o que o pipeline baixa), e `url` continua sendo a página que o cidadão abre.

Em 14/12/2026, 55 dos 154 documentos do acervo não serviam ao chatbot: 30 não baixavam, 24 vinham sem texto útil e 1 trazia só a capa.

| Grupo | Documentos | O que foi feito |
|---|---|---|
| A. Trocar só o link | 35 | Link trocado |
| B. Trocar o link e corrigir a ficha | 8 | Link trocado e ficha corrigida |
| C. Regra que não vale mais | 3 | Mantidos; SEP06-DOC-008 marcado como revogado |
| D. Fonte nova com outro texto | 2 | Link trocado e trechos reescritos |
| E. Sem fonte equivalente | 7 | Mantidos sem mudança |

**Como foi testado:** cada link sugerido foi baixado e lido com o pipeline do projeto (#92). "Trechos confirmados" diz quantos trechos do acervo aparecem no texto novo, pela mesma regra do pipeline. Isso não substitui a leitura do curador nem confirma a vigência da norma.

**Limite das fontes:** os textos da SEFAZ-MT e da Câmara dos Deputados são para consulta. Só o Diário Oficial tem valor legal.

## A. Trocar só o link (35)

### Fichas do portal de serviços de MT (12)

O título de cada PDF foi comparado com o da ficha original, e todos batem.

| Documento | Título | Link atual | Link sugerido | Trechos confirmados | Observação |
|---|---|---|---|---|---|
| SEP02-DOC-012 | Solicitar Licença para Tratamento da Própria Saúde — Catálogo de Serviços / Carta de Serviço... | [abrir](https://portal.mt.gov.br/catalog/solicitar-licenca-para-tratamento-da-propria-saude) | [abrir](https://portal.mt.gov.br/v1/catalog/solicitar-licenca-para-tratamento-da-propria-saude/pdf) | 2/2 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP04-DOC-001 | Emitir Holerite de Servidor Público do Poder Executivo de Mato Grosso | [abrir](https://portal.mt.gov.br/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso) | [abrir](https://portal.mt.gov.br/v1/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso/pdf) | 8/8 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP06-DOC-003 | Solicitar Aproveitamento de Tempo de Serviço Anterior no Estado de Mato Grosso | [abrir](https://portal.mt.gov.br/catalog/solicitar-aproveitamento-de-tempo-de-servico-anterior-no-estado-de-mato-grosso) | [abrir](https://portal.mt.gov.br/v1/catalog/solicitar-aproveitamento-de-tempo-de-servico-anterior-no-estado-de-mato-grosso/pdf) | 5/5 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP06-DOC-014 | Participar dos Cursos Presenciais de Pós-Graduação — Lato Sensu oferecidos pela Escola de Go... | [abrir](https://portal.mt.gov.br/catalog/participar-dos-cursos-presenciais-de-pos-graduacao-lato-sensu-oferecidos-pela-escola-de-governo) | [abrir](https://portal.mt.gov.br/v1/catalog/participar-dos-cursos-presenciais-de-pos-graduacao-lato-sensu-oferecidos-pela-escola-de-governo/pdf) | 2/2 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP06-DOC-015 | Emitir Holerite de Servidor Público do Poder Executivo de Mato Grosso | [abrir](https://portal.mt.gov.br/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso) | [abrir](https://portal.mt.gov.br/v1/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso/pdf) | 1/1 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP07-DOC-009 | Solicitar Licença para Tratamento da Própria Saúde | [abrir](https://portal.mt.gov.br/catalog/solicitar-licenca-para-tratamento-da-propria-saude) | [abrir](https://portal.mt.gov.br/v1/catalog/solicitar-licenca-para-tratamento-da-propria-saude/pdf) | 5/5 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP07-DOC-010 | Solicitar Licença Prêmio | [abrir](https://portal.mt.gov.br/catalog/solicitar-licenca-premio) | [abrir](https://portal.mt.gov.br/v1/catalog/solicitar-licenca-premio/pdf) | 2/2 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP07-DOC-011 | Consultar Extrato de Licença Prêmio | [abrir](https://portal.mt.gov.br/catalog/consultar-extrato-de-licenca-premio) | [abrir](https://portal.mt.gov.br/v1/catalog/consultar-extrato-de-licenca-premio/pdf) | 1/1 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP08-DOC-007 | Emitir Holerite de Servidor Público do Poder Executivo de Mato Grosso | [abrir](https://portal.mt.gov.br/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso) | [abrir](https://portal.mt.gov.br/v1/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso/pdf) | 2/2 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP09-DOC-011 | Realizar Censo Previdenciário (Catálogo de Serviços do Governo de Mato Grosso) | [abrir](https://portal.mt.gov.br/catalog/realizar-censo-previdenciario) | [abrir](https://portal.mt.gov.br/v1/catalog/realizar-censo-previdenciario/pdf) | 7/7 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP10-DOC-003 | Solicitar Aproveitamento de Tempo de Serviço Anterior no Estado de Mato Grosso | [abrir](https://portal.mt.gov.br/catalog/solicitar-aproveitamento-de-tempo-de-servico-anterior-no-estado-de-mato-grosso) | [abrir](https://portal.mt.gov.br/v1/catalog/solicitar-aproveitamento-de-tempo-de-servico-anterior-no-estado-de-mato-grosso/pdf) | 5/5 | PDF do botão "Baixar versão em PDF" da mesma ficha |
| SEP10-DOC-004 | Consultar Diário Oficial | [abrir](https://portal.mt.gov.br/catalog/consultar-diario-oficial) | [abrir](https://portal.mt.gov.br/v1/catalog/consultar-diario-oficial/pdf) | 1/1 | PDF do botão "Baixar versão em PDF" da mesma ficha |

### Leis e decretos federais (17)

O site do Planalto recusa a conexão do pipeline.

| Documento | Título | Link atual | Link sugerido | Trechos confirmados | Observação |
|---|---|---|---|---|---|
| SEP03-DOC-014 | Lei nº 12.527, de 18 de novembro de 2011 — Lei de Acesso à Informação (LAI) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2011/lei/l12527.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2011/lei-12527-18-novembro-2011-611802-normaatualizada-pl.html) | 1/1 | Texto atualizado, na Câmara dos Deputados |
| SEP04-DOC-011 | Lei nº 12.527, de 18 de novembro de 2011 (Lei de Acesso à Informação) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2011/lei/l12527.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2011/lei-12527-18-novembro-2011-611802-normaatualizada-pl.html) | 1/1 | Texto atualizado, na Câmara dos Deputados |
| SEP05-DOC-011 | Lei nº 12.527, de 18 de novembro de 2011 (Lei de Acesso à Informação — LAI) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2011/lei/l12527.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2011/lei-12527-18-novembro-2011-611802-normaatualizada-pl.html) | 1/1 | Texto atualizado, na Câmara dos Deputados |
| SEP07-DOC-015 | Lei nº 12.527, de 18 de novembro de 2011 — Lei de Acesso à Informação (LAI) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2011/lei/l12527.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2011/lei-12527-18-novembro-2011-611802-normaatualizada-pl.html) | 1/1 | Texto atualizado, na Câmara dos Deputados |
| SEP10-DOC-008 | Lei nº 12.527, de 18 de novembro de 2011 — Regula o acesso a informações previsto no inciso ... | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2011/lei/l12527.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2011/lei-12527-18-novembro-2011-611802-normaatualizada-pl.html) | 6/6 | Texto atualizado, na Câmara dos Deputados |
| GERAL-DOC-013 | Lei nº 13.709, de 14 de agosto de 2018 - Lei Geral de Proteção de Dados Pessoais (LGPD) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2018/lei-13709-14-agosto-2018-787077-normaatualizada-pl.html) | 1/1 | Texto atualizado, na Câmara dos Deputados |
| SEP03-DOC-015 | Lei nº 13.709, de 14 de agosto de 2018 — Lei Geral de Proteção de Dados Pessoais (LGPD), tex... | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2018/lei-13709-14-agosto-2018-787077-normaatualizada-pl.html) | 4/4 | Texto atualizado, na Câmara dos Deputados |
| SEP04-DOC-013 | LEI Nº 13.709, DE 14 DE AGOSTO DE 2018 — Lei Geral de Proteção de Dados Pessoais (LGPD) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2018/lei-13709-14-agosto-2018-787077-normaatualizada-pl.html) | 2/2 | Texto atualizado, na Câmara dos Deputados |
| SEP05-DOC-010 | Lei nº 13.709, de 14 de agosto de 2018 (Lei Geral de Proteção de Dados Pessoais — LGPD) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2018/lei-13709-14-agosto-2018-787077-normaatualizada-pl.html) | 1/1 | Texto atualizado, na Câmara dos Deputados |
| SEP07-DOC-014 | Lei nº 13.709, de 14 de agosto de 2018 — Lei Geral de Proteção de Dados Pessoais (LGPD) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2018/lei-13709-14-agosto-2018-787077-normaatualizada-pl.html) | 0/0 | Documento sem trechos para conferir |
| SEP08-DOC-012 | Lei nº 13.709, de 14 de agosto de 2018 — Lei Geral de Proteção de Dados Pessoais (LGPD) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2018/lei-13709-14-agosto-2018-787077-normaatualizada-pl.html) | 3/3 | Texto atualizado, na Câmara dos Deputados |
| SEP09-DOC-013 | Lei nº 13.709, de 14 de agosto de 2018 — Lei Geral de Proteção de Dados Pessoais (LGPD) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709compilado.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2018/lei-13709-14-agosto-2018-787077-normaatualizada-pl.html) | 3/3 | Texto atualizado, na Câmara dos Deputados |
| GERAL-DOC-014 | Lei nº 14.129, de 2021 - Lei do Governo Digital | [abrir](https://planalto.gov.br/ccivil_03/_ato2019-2022/2021/Ret/L14129-rep.doc) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2021/lei-14129-29-marco-2021-791203-normaatualizada-pl.html) | 1/1 | Texto atualizado, na Câmara dos Deputados |
| SEP09-DOC-014 | Lei nº 14.129/2021 — Dispõe sobre a digitalização da Administração Pública, prestação digita... | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2019-2022/2021/lei/l14129.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2021/lei-14129-29-marco-2021-791203-normaatualizada-pl.html) | 2/2 | Texto atualizado, na Câmara dos Deputados |
| SEP04-DOC-012 | DECRETO Nº 7.724, DE 16 DE MAIO DE 2012 | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2012/decreto/d7724.htm) | [abrir](https://www2.camara.leg.br/legin/fed/decret/2012/decreto-7724-16-maio-2012-612993-normaatualizada-pe.html) | 2/2 | Texto atualizado, na Câmara dos Deputados |
| SEP05-DOC-008 | Lei nº 10.833, de 29 de dezembro de 2003 | [abrir](https://www.planalto.gov.br/ccivil_03/leis/2003/l10.833.htm) | [abrir](https://www2.camara.leg.br/legin/fed/lei/2003/lei-10833-29-dezembro-2003-497045-normaatualizada-pl.html) | 1/1 | Texto atualizado, na Câmara dos Deputados |
| SEP05-DOC-009 | Decreto nº 9.580, de 22 de novembro de 2018 (Regulamento do Imposto sobre a Renda — RIR/2018) | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/decreto/d9580.htm) | [abrir](https://www2.camara.leg.br/legin/fed/decret/2018/decreto-9580-22-novembro-2018-787360-normaatualizada-pe.html) | 1/1 | Texto muito longo (398 páginas em PDF): pesa na indexação |

### Normas de Mato Grosso (6)

O certificado de segurança do site atual é inválido ou venceu.

| Documento | Título | Link atual | Link sugerido | Trechos confirmados | Observação |
|---|---|---|---|---|---|
| SEP02-DOC-006 | Instrução Normativa nº 001/2023/SEPLAG — Dispõe sobre a criação da Pasta Funcional Digital -... | [abrir](https://normativa.mt.gov.br/instrucao-normativa-sad-mt-1-2023-dispoe-sobre-a-criacao-da-pasta-funcional-digital-pfd-dos-servidores-publicos-no-ambito-da-administracao-direta-autarquica-e-fundacional-do-poder-executivo-do-estado-de-mato-grosso-e-da-outras-providencias) | [abrir](https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/5edf9c5193c58088032567580038916b/8dda7fed3177f8d0042589420054500f?OpenDocument) | 1/1 | O ato é da SEPLAG, não da SAD. Mesma norma de SEP06-DOC-002 |
| SEP06-DOC-002 | Instrução Normativa SAD/MT nº 1/2023 — Dispõe sobre a criação da Pasta Funcional Digital (PF... | [abrir](https://normativa.mt.gov.br/instrucao-normativa-sad-mt-1-2023-dispoe-sobre-a-criacao-da-pasta-funcional-digital-pfd-dos-servidores-publicos-no-ambito-da-administracao-direta-autarquica-e-fundacional-do-poder-executivo-do-estado-de-mato-grosso-e-da-outras-providencias) | [abrir](https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/5edf9c5193c58088032567580038916b/8dda7fed3177f8d0042589420054500f?OpenDocument) | 1/1 | O ato é da SEPLAG, não da SAD. Mesma norma de SEP02-DOC-006 |
| SEP06-DOC-005 | Decreto nº 1.599, de 06 de agosto de 2025 — Regimento Interno da Secretaria de Estado de Mei... | [abrir](https://www.sema.mt.gov.br/transparencia/index.php/documentos/159/Regimento-Interno/7476/Decreto-n-1599-2025-de-06-08-2025-Regimento-Interno.pdf) | [abrir](https://www.seplag.mt.gov.br/documents/d/asset-library-76706404/sema-decreto-n-1-599-2025-de-06-08-2025-pdf) | 1/1 | Usar o link da SEPLAG que já está na ficha. Mesmo decreto de SEP09-DOC-009 |
| SEP09-DOC-009 | Decreto nº 1.599, de 06 de agosto de 2025 (Regimento Interno da Secretaria de Estado de Meio... | [abrir](https://www.sema.mt.gov.br/transparencia/index.php/documentos/159/Regimento-Interno/7476/Decreto-n-1599-2025-de-06-08-2025-Regimento-Interno.pdf) | [abrir](https://www.seplag.mt.gov.br/documents/d/asset-library-76706404/sema-decreto-n-1-599-2025-de-06-08-2025-pdf) | 1/1 | Usar o link da SEPLAG que já está na ficha. Mesmo decreto de SEP06-DOC-005 |
| SEP10-DOC-006 | Decreto nº 512, de 04 de junho de 2020 (institui os procedimentos para produção, gestão, tra... | [abrir](https://normativa.mt.gov.br/decreto-512-2020-institui-os-procedimentos-para-producao-gestao-tramitacao-armazenamento-preservacao-seguranca-e-acesso-a-documentos-e-informacoes-arquivisticas-em-ambiente-digital-alinhado-com-o-programa-simplifica-mt-no-ambito-do-poder-executivo-do-estado-de-mato-v2) | [abrir](https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/07fa81bed2760c6b84256710004d3940/9d847aa09eb2a86404258581006ce8c9?OpenDocument) | 1/1 | O trecho é uma nota da base da SEFAZ, não texto do decreto |
| SEP10-DOC-007 | Decreto nº 511, de 04 de junho de 2020 (estabelece diretrizes e define procedimentos para a ... | [abrir](https://normativa.mt.gov.br/decreto-511-2020-estabelece-diretrizes-e-define-procedimentos-para-a-producao-gestao-preservacao-e-acesso-continuo-aos-documentos-arquivisticos-digitais-no-ambito-do-poder-executivo-do-estado-de-mato-grosso-e-da-outras-providencias-v2) | [abrir](https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/5edf9c5193c58088032567580038916b/524541311697a32604258581006b5942?OpenDocument) | 1/1 | O trecho é uma nota da base da SEFAZ, não texto do decreto |

## B. Trocar o link e corrigir a ficha (8)

| Documento | Título | Link atual | Link sugerido | Trechos confirmados | Observação |
|---|---|---|---|---|---|
| GERAL-DOC-006 | Página do Órgão SEPLAG - Secretaria de Estado de Planejamento e Gestão e Fichas de Serviços ... | [abrir](https://portal.mt.gov.br/orgao/secretaria-de-estado-de-planejamento-e-gestao) | [abrir](https://portal.mt.gov.br/v1/department/secretaria-de-estado-de-planejamento-e-gestao) | 9/9, somando as 6 fontes | Dividir em 6 documentos: este link e os PDFs listados abaixo da tabela |
| GERAL-DOC-011 | Cartilha LGPD - Guia Simplificado para a Proteção de Dados Pessoais (CGE-MT) e Decretos Esta... | [abrir](https://conhecimento.cge.mt.gov.br/books/manuais/page/cartilha-lgpd/export/pdf) | [abrir](https://www.cge.mt.gov.br/documents/d/cge/decreto-n-1427-2025-protecao-de-dados-pessoais) | 1/2 | Dividir em 2. O outro trecho é do preâmbulo do Decreto 1.691/2025: [abrir](https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/2b2e6c5ed54869788425671300480214/a6ff1c95ddb1153903258d170051d17d?OpenDocument). Nenhum dos dois vinha da cartilha |
| GERAL-DOC-012 | Lei nº 12.527, de 18 de novembro de 2011 (Lei de Acesso à Informação) e Decreto Federal nº 7... | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2011/lei/l12527.htm) | [abrir](https://www2.camara.leg.br/legin/fed/decret/2012/decreto-7724-16-maio-2012-612993-normaatualizada-pe.html) | 1/1 | A ficha mistura a LAI com o Decreto 7.724. O trecho é do decreto: corrigir o título |
| SEP04-DOC-005 | Perguntas Frequentes — Secretaria de Estado de Planejamento e Gestão (SEPLAG) | [abrir](https://portal.mt.gov.br/orgao/secretaria-de-estado-de-planejamento-e-gestao?aba=perguntas-frequentes) | [abrir](https://portal.mt.gov.br/v1/faq/services?search=consignado) | 2/2 | Exigiu ajustar a leitura de JSON do pipeline. SEP04-FATO-017 ficou só com a resposta |
| SEP08-DOC-005 | Perguntas Frequentes — Secretaria de Estado de Planejamento e Gestão (SEPLAG) | [abrir](https://portal.mt.gov.br/orgao/secretaria-de-estado-de-planejamento-e-gestao?aba=perguntas-frequentes) | [abrir](https://portal.mt.gov.br/v1/faq/services?search=consignado) | 5/5 | Exigiu o mesmo ajuste |
| SEP05-DOC-003 | Portal e-GProcessos SEPLAG-MT — Endereço Institucional e Macroprocessos de Gestão de Pessoas | [abrir](https://egprocessos.seplag.mt.gov.br/homepage/sistema/2) | [abrir](https://egprocessos.seplag.mt.gov.br/homepage/lista/sistema/1/macro-processo/) | 2/3 | O trecho do endereço (SEP05-FATO-011) foi mantido, mas só está no rodapé da página em `url` e não se confirma |
| SEP08-DOC-013 | Decreto nº 7.724, de 16 de maio de 2012 — Regulamenta a Lei nº 12.527, de 18 de novembro de ... | [abrir](https://www.planalto.gov.br/ccivil_03/_ato2011-2014/2012/decreto/d7724.htm) | [abrir](https://www2.camara.leg.br/legin/fed/decret/2012/decreto-7724-16-maio-2012-612993-normaatualizada-pe.html) | 0/1 | O trecho é a redação antiga do art. 11, § 1º, mudada pelo Decreto 11.527/2023. Atualizar trecho e afirmação |
| SEP10-DOC-012 | Relatório de Gestão Anual da Ouvidoria — 2023 | [abrir](https://www.jucemat.mt.gov.br/uploads/annual_ombudsman_report/document/7/Relat%C3%B3rio_de_Gest%C3%A3o_Anual_da_Ouvidoria_2023.pdf) | [abrir](https://www.jucemat.mt.gov.br/uploads/annual_ombudsman_report/document/11/Relat%C3%B3rio_de_Gest%C3%A3o_Anual_da_Ouvidoria_-_2024.pdf) | 1/1 | É o relatório de 2024, não o de 2023: corrigir título e ano. O endereço do Fale Cidadão citado é antigo |

PDFs que completam o `GERAL-DOC-006`:
- [emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso](https://portal.mt.gov.br/v1/catalog/emitir-holerite-de-servidor-publico-do-poder-executivo-de-mato-grosso/pdf)
- [solicitar-aproveitamento-de-tempo-de-servico-anterior-no-estado-de-mato-grosso](https://portal.mt.gov.br/v1/catalog/solicitar-aproveitamento-de-tempo-de-servico-anterior-no-estado-de-mato-grosso/pdf)
- [apresentar-declaracao-anual-de-bens-e-valores](https://portal.mt.gov.br/v1/catalog/apresentar-declaracao-anual-de-bens-e-valores/pdf)
- [cadastrar-proposta-para-participar-das-contratacoes-publicas](https://portal.mt.gov.br/v1/catalog/cadastrar-proposta-para-participar-das-contratacoes-publicas/pdf)
- [acessar-boletim-de-indicadores-de-pessoal](https://portal.mt.gov.br/v1/catalog/acessar-boletim-de-indicadores-de-pessoal/pdf)

## C. Regra que não vale mais, ou pode não valer (3)

A recomendação era retirar os três. Foram mantidos. A LC 66/1999 foi marcada como revogada e saiu das respostas; o chat ainda pode citar as outras duas: ver [`lacunas-acervo.md`](lacunas-acervo.md).

| Documento | Título | Link atual | Link sugerido | Trechos confirmados | Observação |
|---|---|---|---|---|---|
| SEP06-DOC-007 | Decreto nº 952, de 2021 — Altera dispositivos do Decreto nº 658, de 30 de setembro de 2020, ... | [abrir](https://normativa.mt.gov.br/decreto-952-2021-altera-dispositivos-do-decreto-no-658-de-30-de-setembro-de-2020-que-atualiza-medidas-excepcionais-de-carater-temporario-para-a-prevencao-dos-riscos-de-disseminacao-do-coronavirus-covid-19-no-ambito-interno-do-poder-executivo-do-estado-de-mato-grosso-v2) | [abrir](https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/07fa81bed2760c6b84256710004d3940/0e24bd125aba1f51042586dc00700bb5?OpenDocument) | 1/1 | O decreto que ele alterava (658/2020) foi revogado pelo Decreto 550/2023 |
| SEP06-DOC-008 | Lei Complementar Estadual nº 66, de 1999 (Carreira de Técnico Regulador no Estado de Mato Gr... | [abrir](https://normativa.mt.gov.br/lei-complementar-estadual-66-1999) | [abrir](https://app1.sefaz.mt.gov.br/sistema/legislacao/leicomplestadual.nsf/9733a1d3f5bb1ab384256710004d4754/2915d8931161b728032568720041ef50?OpenDocument) | 1/1 | Lei revogada pela LC 429/2011, segundo a página da SEFAZ |
| SEP09-DOC-008 | Decreto Estadual sobre Atualização Cadastral Anual (registro na base legislativa SEFAZ-MT) | [abrir](http://app1.sefaz.mt.gov.br/0325677500623408/7C7B6A9347C50F55032569140065EBBF/D80944A5402B3B5B84257B8A0060AE92) | [abrir](https://www.saude.mt.gov.br/storage/old/files/1810-%5B8755-231017-SES-MT%5D.pdf) | 1/1 | É o Decreto 1.810/2013. O Decreto 614/2016 passou a tratar do assunto. Revogação expressa não encontrada |

## D. Fonte nova com outro texto (2)

| Documento | Título | Link atual | Link sugerido | Trechos confirmados | Observação |
|---|---|---|---|---|---|
| SEP06-DOC-012 | Extrato do Diário Oficial publicado pela JUCEMAT (Consolidação da IN nº 15/2022/SEPLAG até a... | [abrir](https://ns1.jucemat.mt.gov.br/uploads/contract_document/contract_document/482/TERMO_ADITIVO_APOSTILAMENTO_%2B_EXTRATO_DOE.pdf) | [abrir](https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/07fa81bed2760c6b84256710004d3940/8b044c04da43f3ce0425891a0047e7f1?OpenDocument) | 0/1 | O link atual é de um aditivo da JUCEMAT. O sugerido é a própria IN 15/2022, consolidada: reescrever trecho, título e afirmação |
| SEP10-DOC-010 | Acesso à Informação — Resumo do Processo de Pedido de Informação na SEMA-MT e Recursos em Ca... | [abrir](https://www.sema.mt.gov.br/transparencia/index.php/documentos/163/E-sic/1167/Pedido-de-informacao---fluxo-e-prazos.pdf) | [abrir](https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/07fa81bed2760c6b84256710004d3940/9dfa2e49187741ef0425866800651bb5?OpenDocument) | 0/2 | A cartilha da SEMA não existe em outro site. O sugerido é o Decreto 806/2021, que regula o tema hoje: reescrever os dois trechos |

## E. Sem fonte equivalente (7)

A recomendação era retirar. Foram mantidos, e os trechos seguem sem confirmação.

| Documento | Título | Link atual | Link sugerido | Trechos confirmados | Observação |
|---|---|---|---|---|---|
| SEP01-DOC-013 | Tomar Posse no Cargo Efetivo (Portal MT.gov.br) | [abrir](https://portal.mt.gov.br/app/tomar-posse-concurso) | nenhum | – | O único trecho é o título da página. A IN 013/2023/SEPLAG explica a posse e pode entrar como documento novo: [abrir](https://app1.sefaz.mt.gov.br/sistema/legislacao/legislacaotribut.nsf/5edf9c5193c58088032567580038916b/37c3e944ff6fde1b04258a0c0050272d?OpenDocument) |
| SEP03-DOC-002 | Portal de Recadastramento — Recadastramento 2026 | [abrir](https://servicos.seplag.mt.gov.br/recadastramento/) | nenhum | – | Tela do portal de recadastramento, montada por JavaScript. O manual que ela indica dá erro 404 |
| SEP04-DOC-004 | Portal de Recadastramento | [abrir](https://servicos.seplag.mt.gov.br/recadastramento/) | nenhum | – | Tela do portal de recadastramento, montada por JavaScript. O manual que ela indica dá erro 404 |
| SEP09-DOC-001 | Portal de Recadastramento | [abrir](https://servicos.seplag.mt.gov.br/recadastramento/) | nenhum | – | Tela do portal de recadastramento, montada por JavaScript. O manual que ela indica dá erro 404 |
| SEP04-DOC-003 | Portal do Servidor | [abrir](https://servicos.seplag.mt.gov.br/portalservidor/) | nenhum | – | Tela de login: não tem informação a citar |
| SEP05-DOC-004 | Perguntas e Respostas — Políticas de Gestão de Pessoas | [abrir](http://www.gestao.mt.gov.br/images/gestao-de-pessoas/arquivos/PERGUNTAS_E_RESPOSTAS_POLITICAS_GESTAO_DE_PESSOAS.pdf) | nenhum | – | PDF sem texto legível. O trecho está cortado e sem data. Nenhuma outra cópia encontrada |
| SEP10-DOC-013 | Consulta de Requerimentos — AgendamentoPrev / MTPrev | [abrir](https://segurado.mtprev.mt.gov.br/agendamento/servlet/br.com.agendamentoprev.consultarrequerimento) | nenhum | – | Formulário de consulta: não tem informação a citar |
