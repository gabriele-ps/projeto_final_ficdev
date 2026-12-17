"""Camada de domínio: estados, regras de negócio e serviços (Squad Núcleo).

Toda mudança de estado, permissão de transição e auditoria fica aqui, nunca no LLM nem no
router (CONTRIBUTING.md, regra 5). Módulos:

- :mod:`~seplag_ia.dominio.estados`: enums ``SituacaoSolicitacao`` e ``SituacaoRelatorio``
  (iguais ao contrato) e as tabelas imutáveis de transições do §10 e §10.1, com quem pode
  dispará-las e quais são automáticas.
- :mod:`~seplag_ia.dominio.permissoes`: enums ``Permissao`` e ``Papel`` (iguais ao contrato) e a
  matriz única ``PERMISSOES_POR_PAPEL`` do §5 (RBAC, #27).
- :mod:`~seplag_ia.dominio.maquina_estados`: ``MaquinaEstados.transicionar()``, que valida a
  transição e o ator, grava situação, histórico e auditoria numa só unidade de trabalho e
  dispara as automáticas (``reprovada → em_correcao``; publicar e ``aprovada → respondida``).
- :mod:`~seplag_ia.dominio.auditoria`: eventos de ``audit.evento`` com cadeia de hash
  SHA-256 e ``verificar_cadeia()``.
- :mod:`~seplag_ia.dominio.repositorios`: portas (``Protocol``) de persistência e a
  implementação em memória usada nos testes e na demo; a de Postgres (uma transação com
  situação, histórico e ``audit.evento``) em :mod:`~seplag_ia.dominio.repositorios_postgres`.
- :mod:`~seplag_ia.dominio.solicitacoes`: criação com protocolo ``SEPLAG-AAAA-NNNNNN`` e
  ``Idempotency-Key``, posse (404 para quem não é dono), anexos e a visão pública do solicitante
  (#28); implementação em memória em :mod:`~seplag_ia.dominio.solicitacoes_memoria`.
- :mod:`~seplag_ia.dominio.situacao_publica`: estado interno → ``SituacaoPublica`` (ADR-006),
  linha do tempo agrupada e o 409 convertido para o solicitante.
- :mod:`~seplag_ia.dominio.anexos`: tamanho (≤ 4 MB), tipo por *magic bytes* e nome saneado (RF02).
- :mod:`~seplag_ia.dominio.processamento`: a ``PortaSolicitacao`` do Workflow
  ``ProcessarSolicitacao`` sobre a revisão e a máquina de estados (#179); armazenamento em
  :mod:`~seplag_ia.dominio.processamento_memoria` e :mod:`~seplag_ia.dominio.processamento_postgres`.
- :mod:`~seplag_ia.dominio.catalogo`: leitura de ``config/dominio/servicos.json`` e o prazo de
  complementação com fonte (ADR-007).
"""
