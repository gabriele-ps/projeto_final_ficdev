"""Camada de domínio: estados, regras de negócio e serviços (Squad Núcleo).

Toda mudança de estado, permissão de transição e auditoria fica aqui, nunca no LLM nem no
router (CLAUDE.md, regra 5). Módulos:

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
  implementação em memória usada nos testes e na demo; a de Postgres usará as tabelas
  propostas no PR #86, em revisão (TODO(#29)).
"""
