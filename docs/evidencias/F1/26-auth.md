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
| Sem `JWT_SEGREDO` em produção, a API não sobe | `test_app_publicado_sem_jwt_segredo_nao_sobe` | Passou |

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
python scripts/verificar_segredos.py --todos  -> ok: 141 arquivo(s) sem segredos
ruff check .                                  -> All checks passed!
ruff format --check .                         -> 120 files already formatted
python scripts/validar_contratos.py           -> contratos ok
pytest -q --cov                               -> 512 passed, 16 skipped (integração sem DATABASE_URL)
  core/seguranca/{codigos,cpf,senhas,tokens}.py 100% · dominio/autenticacao.py 99% · TOTAL 99%
```

## Revisão da QA (lacunas fechadas, sem bugs novos)
Acrescentados 14 casos em `test_api_auth.py`: Bearer forjado (`alg=none`, chave errada, outro algoritmo, sem `exp`, `tipo` errado, sessão inexistente) com 401 e `WWW-Authenticate`; refresh opaco como Bearer e vice-versa; refresh após logout com erro igual ao desconhecido; código de outro desafio; cadastro duplicado indistinguível em status, cabeçalhos e tamanho; CPF com dígitos Unicode (fullwidth e árabe-índico); varredura de PII em todos os atributos do `LogRecord` e nas respostas de erro.

## Pendências
- Repositório Postgres (`TODO(#26)` em `dominio/autenticacao.py`), que depende das migrações da #11: CPF e e-mail cifrados com `*_hmac`, `UPDATE ... WHERE usado_em IS NULL` para os consumos e incremento atômico de `falhas_login`.
- Notificador SMTP (RF21), 2FA no login (#36), recuperação de senha (RF15) e rate limit por tabela (RNF-SEG-06).
- Variável nova para o `.env.example`: `JWT_SEGREDO`.
