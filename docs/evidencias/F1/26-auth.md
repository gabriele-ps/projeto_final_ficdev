# Evidências da issue #26: cadastro e login com CPF, senha forte (scrypt) e JWT + refresh

Data: 2026-12-12 · Branch: `feat/nucleo/26-auth-cpf-jwt` (com `origin/develop` mesclada) · Linux, Python 3.12.3.
Dados fictícios: os CPFs foram gerados nos testes (`tests/unit/apoio_auth.py`) e os e-mails usam `@exemplo.gov.br`.

Escopo: a parte que não depende do banco. A persistência em `app.usuario`, sessão, refresh e OTP fica para depois das migrações da #11.

## Decisões (com fonte)
| Tema | Decisão | Fonte |
|---|---|---|
| Política de senha | ≥ 12 caracteres; maiúscula, minúscula, dígito e símbolo; lista embutida de senhas comuns (sem acento, sem distinguir maiúsculas, também só pelas letras e com "leet" desfeito); não pode conter nome (partes com ≥ 3 letras), CPF (11 dígitos) nem e-mail (inteiro ou parte local); máximo de 128 caracteres | docs/01 RNF-SEG-01; schema `Senha` |
| Hash | `hashlib.scrypt` n=2¹⁴, r=8, p=1, salt de 16 bytes, chave de 32 bytes; formato `scrypt$v1$n=..,r=..,p=..$salt$hash`; senha normalizada em NFKC; `hmac.compare_digest`; `precisa_rehash` refaz o hash no login; os parâmetros lidos do hash têm limites (anti-DoS) | docs/01 RNF-SEG-02 |
| Access token | JWT HS256 de 15 min; claims `sub`, `papeis`, `sid`, `jti`, `iat`, `exp`, `iss`, `tipo=acesso`; só HS256, claims obrigatórios, sem tolerância de relógio | RNF-SEG-04; `bearerJWT` do contrato |
| Refresh | **opaco** (256 bits), 7 dias, guardado só como SHA-256 e rotacionado a cada uso; o reuso revoga a sessão inteira. Diverge do pedido de "refresh JWT": a RNF-SEG-04 e o schema `Tokens` exigem token opaco | RNF-SEG-04; `Tokens.refresh_token` |
| Chave | `JWT_SEGREDO` (≥ 32 bytes) obrigatório em `preview`/`producao`; chave efêmera com aviso em `desenvolvimento`/`teste`. Subchaves separadas por HMAC para o JWT e para o HMAC dos códigos | ADR-001 (PyJWT) |
| Código por e-mail | 6 dígitos com `secrets`, HMAC ligado ao `desafio_id`, 10 min, 5 tentativas, uso único, reenvio após 60 s (até 5 reenvios por desafio) | RF13, RF14, RNF-SEG-03 |
| Login | Erro genérico "CPF/e-mail ou senha inválidos."; scrypt contra um hash fictício quando o usuário não existe (o hash é gerado na subida); bloqueio progressivo a partir da 5ª falha (1, 2, 4... até 60 min) | RF14; docs/02 §5 |
| Enumeração | Um cadastro com CPF ou e-mail já existente recebe 202 idêntico, e o titular da conta existente recebe um aviso; o reenvio responde sempre 202 | contrato `auth_cadastrar`, `auth_reenviar_codigo` |
| Logout | Revoga a sessão (`sid`). Além do contrato, `usuario_atual` recusa access tokens de sessão revogada (mais restritivo, compatível) | contrato `auth_logout` |

## Matriz critério → teste → resultado
| Critério | Teste | Resultado |
|---|---|---|
| CPF válido, inválido, repetido e não ASCII | `test_seguranca_cpf_senhas.py::test_cpf_*` | Passou (o teste revelou que dígitos Unicode passavam pela regex, corrigido com `re.ASCII`) |
| Política de senha (composição, comum, dados pessoais) | `test_senha_*` | Passou |
| scrypt: hash diferente para a mesma senha, verificação, rehash, hash malformado | `test_hash_*`, `test_precisa_rehash_por_parametros` | Passou |
| JWT expirado, adulterado, `none`, HS384/HS512, tipo errado, claim ausente | `test_seguranca_tokens.py` | Passou |
| Rotação; o reuso revoga a família; corrida no consumo | `test_dominio_autenticacao.py::test_rotacao_do_refresh`, `test_reuso_*`, `test_corrida_*` | Passou |
| Logout revoga só o `sid` | `test_logout_revoga_o_sid_e_so_ele`, `test_api_auth.py::test_logout_204_revoga_a_sessao` | Passou |
| Erro genérico igual (inexistente × senha errada) | `test_login_erro_generico_*` (domínio e HTTP, corpo idêntico) | Passou |
| Desafio: expiração, 5 tentativas, uso único, reenvio | `test_codigo_*`, `test_reenvio_*` | Passou |
| Respostas iguais ao contrato | `test_api_auth.py` valida `DesafioCodigo`, `LoginResposta`, `Tokens`, `UsuarioSessao` e `Problema` lidos de `contracts/openapi.yaml` | Passou |
| 403 aceite-pendente | `test_aceite_pendente_403_fora_do_auth_mas_eu_funciona` | Passou |
| Nenhuma PII nos logs | `test_fluxo_completo_nao_registra_pii_nem_segredos`, `test_fluxo_http_nao_registra_pii_nem_segredos` (registros brutos e JSON) | Passou |
| Sem `JWT_SEGREDO` em produção, a chave não é resolvida (`ChaveJwtAusente`) | `test_seguranca_tokens.py::test_sem_segredo_em_ambiente_publicado_falha` | Passou |

## Validação ao vivo (uvicorn :8026, AMBIENTE=desenvolvimento, processo encerrado depois)
```
POST /v1/auth/cadastro            202 {"desafio_id":...,"expira_em":...Z,"reenvio_disponivel_em":...Z}
POST /v1/auth/cadastro (repetido) 202 (mesma forma)
POST /v1/auth/cadastro senha comum 422 erros=[{"campo":"senha","mensagem":"Esta senha é muito comum. Escolha outra."}]
POST /v1/auth/login (pendente)    401 "Confirme seu e-mail com o código enviado antes de entrar."
POST /v1/auth/login (inexistente) 401 www-authenticate: Bearer, "CPF/e-mail ou senha inválidos."
GET  /v1/auth/eu sem token        401
Log do servidor: jwt_chave_efemera, autenticacao_em_memoria, codigo_enviado (só finalidade e desafio_id);
grep por CPF, e-mail e senha no log = 0 linhas.
```
Achado na validação ao vivo: o primeiro login de usuário inexistente levou 129 ms, contra 57 ms nos outros casos, porque o hash fictício era gerado sob demanda. Corrigido no commit `3c21f21`: o hash agora é gerado na criação do serviço.

## Saídas
```
python scripts/verificar_segredos.py --todos  -> ok: 151 arquivo(s) sem segredos
ruff check .                                  -> All checks passed!
ruff format --check .                         -> 130 files already formatted
python scripts/validar_contratos.py           -> contratos ok
pytest -q --cov                               -> 875 passed, 16 skipped (integração sem DATABASE_URL; inclui a #29 vinda da develop)
  core/seguranca/{codigos,cpf,senhas,tokens}.py 100% · dominio/autenticacao.py 99% · TOTAL 99%
```

## Revisão da QA (lacunas fechadas, sem bugs novos)
Acrescentados 14 casos em `test_api_auth.py`: Bearer forjado (`alg=none`, chave errada, outro algoritmo, sem `exp`, `tipo` errado, sessão inexistente) com 401 e `WWW-Authenticate`; refresh opaco como Bearer e vice-versa; refresh após logout com erro igual ao desconhecido; código de outro desafio; cadastro duplicado indistinguível em status, cabeçalhos e tamanho; CPF com dígitos Unicode (fullwidth e árabe-índico); varredura de PII em todos os atributos do `LogRecord` e nas respostas de erro.

## Correções da revisão do nucleo-revisor (atomicidade e endurecimento)
| Achado | Correção | Prova |
|---|---|---|
| TOCTOU nas tentativas do código (lê cópia → checa → grava) | `reservar_tentativa(desafio_id, finalidade, agora) -> Desafio \| None` incrementa **antes** de comparar, só se o desafio estiver aberto | `test_corrida_20_palpites_paralelos_so_5_comparacoes`; sonda: 5 comparações, 5 tentativas |
| `salvar_desafio` do reenvio reabria desafio consumido | `rotacionar_codigo(...) -> bool` atômico (`usado_em IS NULL`, `reenvios < 5`, janela de 60 s); `salvar_desafio`, `ultimo_envio` e `marcar_envio` removidos | `test_corrida_desafio_consumido_nunca_reabre`, `test_corrida_confirmacao_e_reenvio_*`; sonda: `rotacionar_codigo` → False, sem reabrir |
| Lost update em `falhas_login` | `registrar_falha_login`, `registrar_login_ok` (zera e grava `ultimo_login_em`) e `ativar_usuario` (`WHERE status='pendente'`); `salvar_usuario` removido | `test_corrida_10_falhas_paralelas_contam_todas_e_bloqueiam`; sonda: `falhas_login=10`, bloqueio de 32 min |
| Acerto em rajada desfazia o bloqueio (2ª revisão, R2) | `registrar_login_ok(...) -> bool` só grava se `bloqueado_ate IS NULL OR bloqueado_ate <= agora`; se devolver `False`, o login responde o mesmo 401 e não cria sessão | `test_corrida_acerto_nao_desfaz_bloqueio_gravado_pelas_falhas`; sonda_v3 B |
| scrypt com `maxmem` fixo levantava `ValueError` | `maxmem = 128·r·(n+p+2) + 1 MiB`; limites de leitura n ≤ 2¹⁶, r ≤ 8, p ≤ 2; `try/except ValueError` → False | `test_scrypt_*`; sonda: as 3 combinações devolvem False sem levantar |
| `senha_hash`/`cpf` nulos (convidado, PR #86) | tipos `str \| None`; o login verifica contra o hash fictício e devolve o mesmo 401 | `test_convidado_sem_senha_*`; sonda: `verificar_senha(x, None)` → False |
| Throttle do reenvio só para desafio real; memória sem limite | `reservar_janela(chave, agora, intervalo)` com `reenvio:<sha256(id)>` para real e falso; as janelas expiram e há teto de 10 000 | `test_janela_de_reenvio_igual_*`, `test_janelas_expiradas_*`; sonda: 1000 → 1 janela depois de 61 s |
| Versão dos termos diferente da vigente | 422 com `campo: aceite_termos.<tipo>_versao` | `test_cadastro_com_versao_dos_termos_diferente_da_vigente*` |
| `exp=True` aceito; `iat` não conferido | `type(x) is int` para `exp`/`iat`; `iat <= agora` | `test_claims_com_valor_ou_tipo_invalido`; sonda: `exp=True` recusado |
| `autenticar` ignorava o status do usuário | consulta a sessão **e** o usuário; `revogar_sessoes_do_usuario` no Protocol | `test_autenticar_recusa_*`, `test_revogar_todas_as_sessoes_do_usuario` |
| Escritas desiguais no login de conta inexistente | `incrementar_contador("login:<sha256>")`, uma escrita como em "senha errada" | `test_login_inexistente_grava_contador_sem_pii` |
| Recadastro de conta pendente (2ª revisão, R1: **tomada de conta**) | `senha_hash_pendente` removido por completo. Um cadastro com o e-mail de uma conta pendente só reemite o código; senha, nome e CPF da conta nunca mudam por pedido não autenticado. Quem esqueceu a senha antes de confirmar usa a recuperação (RF15) | `test_regressao_cadastro_com_email_de_conta_pendente_nunca_troca_a_senha`; sonda_v3 A |
| `refresh_token` sem limite | `max_length=128` na API e `maxLength: 128` no contrato (1.1.0). O logout não tem corpo no contrato (usa o `sid` do access) | `test_contrato_limita_refresh_token_a_128`, `test_refresh_acima_de_128_caracteres_422` |
| `preview`/`producao` com repositório em memória | A API sobe; `/v1/auth/*`, `usuario_atual` e `usuario_com_aceites_em_dia` respondem 503 `servico-indisponivel`; log de erro `autenticacao_indisponivel` na inicialização; resposta `ServicoIndisponivel` no contrato | `test_publicado_sem_persistencia_sobe_e_so_a_auth_responde_503` (`/health` 200, `/v1/auth/login` 503) e afins |
| Nomes diferentes do PR #86 | `criado_em`/`revogado_em` nas entidades, com `criado_em` vindo do relógio injetado | `test_login_ok_grava_ultimo_login_e_datas_vem_do_relogio` |

Sonda do revisor executada de novo. Partes 1 a 3 sem mudança; partes 4 a 7 adaptadas à API nova em `sonda_v2.py`. Na original, a parte 4 chama `salvar_desafio`, que não existe mais.
```
scrypt 131072 16 1 False
scrypt 131072 8 1 False
scrypt 65536 8 1 False
False
exp=True recusado TokenInvalido
rotacionar_codigo em desafio consumido: False | reaberto: False
palpites comparados com o HMAC: 5 tentativas registradas: 5 (limite 5)
10 falhas paralelas -> falhas_login=10, bloqueado_ate=2026-12-12 00:32:00+00:00
janelas apos 1000 ids aleatorios no mesmo minuto: 1000
janelas 61 s depois (expiradas removidas): 1 | teto: 10000
```

Sonda da 2ª revisão (`sonda_v3.py`), executada depois das correções R1/R2:
```
A) atacante recusado NaoAutenticado
A) vitima entra
B) 11 erradas + 1 certa em paralelo: resultados=['401' x 12] falhas=11 bloqueado_ate=2026-12-12 01:00:00+00:00
C) reenvio imediato real: 429 60
C) reenvio imediato falso: 429 60
D) convidado sem senha: NaoAutenticado CPF/e-mail ou senha inválidos.
```

## Pendências
- Repositório Postgres (`TODO(#26): repositório Postgres (tabelas do PR #86)`): implementar o Protocol com `UPDATE ... WHERE ... RETURNING` (já especificado na docstring) e `app.limite_requisicao` para as janelas. `app.otp` precisa de uma coluna para o hash da senha pendente do recadastro (`senha_hash_pendente`), ou de uma alternativa; isso vai como handoff para o Squad Dados.
- Enquanto o repositório Postgres não existir, a autenticação em `preview` e `producao` responde 503 (o resto da API, inclusive o `/health`, continua no ar).
- Notificador SMTP (RF21), 2FA no login (#36), recuperação de senha (RF15) e rate limit por tabela (RNF-SEG-06).
- `.env.example`: `JWT_SEGREDO` já incluído (commit `1feb89c`).
