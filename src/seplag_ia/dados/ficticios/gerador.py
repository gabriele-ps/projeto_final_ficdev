"""Geração determinística: mesmos parâmetros e catálogo, mesmo lote. Não acessa banco, rede nem relógio."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
from random import Random
from typing import Any
from uuid import UUID, uuid5

from seplag_ia.dados.ficticios import parametros as p
from seplag_ia.dados.ficticios import textos
from seplag_ia.dados.ficticios.calendario import (
    inicio_do_dia,
    proxima_rotina_diaria,
    somar_dias_uteis,
    somar_tempo_util,
)
from seplag_ia.dados.ficticios.cpf import gerar_cpfs_ficticios
from seplag_ia.dados.ficticios.modelo import (
    Citacao,
    Conjunto,
    Conversa,
    ExecucaoIA,
    Feedback,
    Mensagem,
    PedidoComplementacao,
    Revisao,
    Solicitacao,
    Transicao,
    Usuario,
    VersaoResposta,
)
from seplag_ia.dados.ficticios.parametros import Parametros
from seplag_ia.dados.ficticios.servicos import ServicoFormal, carregar_servicos_formais

# Aumente a versão ao mudar o que é gerado: o lote passa a ter outro identificador.
VERSAO_GERADOR = 4
_NAMESPACE = UUID("6f6d2f43-0043-4043-8043-000000000043")
_MODELO_SIMULADO = "modelo-ficticio"
_PROMPT_SIMULADO = "ficticio@1.0.0"


def gerar(parametros: Parametros, servicos: Mapping[str, ServicoFormal] | None = None) -> Conjunto:
    """Gera o lote completo para os parâmetros dados.

    ``servicos`` são os que aceitam solicitação formal, com os prazos. Por padrão, os do catálogo.
    """
    return _Gerador(parametros, carregar_servicos_formais() if servicos is None else servicos).gerar()


def resumir(conjunto: Conjunto) -> dict[str, Any]:
    """Contagens do lote, para o manifesto e para conferência."""
    return {
        "usuarios_por_papel": _contar(u.papel for u in conjunto.usuarios),
        "solicitacoes_por_servico": _contar(s.servico_codigo for s in conjunto.solicitacoes),
        "solicitacoes_por_situacao": _contar(s.situacao for s in conjunto.solicitacoes),
        "revisoes_por_decisao": _contar(r.decisao for r in conjunto.revisoes),
        "feedbacks": _contar(f.avaliacao for f in conjunto.feedbacks),
        "respostas_do_chat_sem_evidencia": sum(m.teve_evidencia is False for m in conjunto.mensagens),
    }


def _contar(valores: Iterable[str]) -> dict[str, int]:
    return dict(sorted(Counter(valores).items()))


class _Gerador:
    def __init__(self, parametros: Parametros, servicos: Mapping[str, ServicoFormal]) -> None:
        self.parametros = parametros
        self.servicos = servicos
        # O catálogo entra na chave: se um serviço, um prazo ou a fonte mudar, o lote muda de identificador.
        prazos = [
            (
                s.codigo,
                s.complementacao.dias,
                s.complementacao.prazo_interno_simulacao,
                sorted((s.complementacao.fonte or {}).items()),
                s.sla_revisao_dias_uteis,
            )
            for s in servicos.values()
        ]
        chave = f"{VERSAO_GERADOR}:{parametros.model_dump_json()}:{prazos}"
        self.lote_id = uuid5(_NAMESPACE, chave)
        # Simulação, não criptografia: precisa ser reprodutível.
        self.rng = Random(chave)  # noqa: S311
        self.fim = inicio_do_dia(parametros.data_referencia)
        self.inicio = self.fim - timedelta(days=parametros.dias)
        self.conjunto = Conjunto(self.lote_id, parametros.model_dump(mode="json"))
        self._protocolos_no_ano: Counter[int] = Counter()
        self._dias = [self.inicio + timedelta(days=n) for n in range(parametros.dias)]
        self._pesos_dias = [
            p.PESO_DIA_SEMANA[dia.weekday()] * (1 + p.CRESCIMENTO_NO_PERIODO * n / parametros.dias)
            for n, dia in enumerate(self._dias)
        ]

    def gerar(self) -> Conjunto:
        c = self.conjunto
        self._gerar_usuarios()
        for momento in sorted(self._sortear_momento() for _ in range(self.parametros.solicitacoes)):
            self._gerar_solicitacao(momento)
        for _ in range(self.parametros.conversas - len(c.conversas)):
            self._gerar_conversa(
                self._sortear_solicitante(), self.sortear(p.PESO_CONVERSA), self._sortear_momento()
            )
        self._ajustar_criacao_dos_usuarios()
        c.conversas.sort(key=lambda x: (x.criado_em, x.id))
        c.mensagens.sort(key=lambda x: (x.criado_em, x.id))
        c.execucoes.sort(key=lambda x: (x.iniciado_em, x.id))
        # Ordenação estável: preserva a sequência das transições que ocorrem no mesmo instante.
        c.historico.sort(key=lambda x: x.ocorrido_em)
        return c

    # --- sorteios ---

    def criar_id(self, entidade: str, *partes: object) -> UUID:
        return uuid5(self.lote_id, ":".join([entidade, *map(str, partes)]))

    def ocorre(self, probabilidade: float) -> bool:
        return self.rng.random() < probabilidade

    def sortear_duracao(self, mediana: timedelta, dispersao: float) -> timedelta:
        """Duração log-normal: a maioria perto da mediana, com cauda longa. Em segundos inteiros."""
        fator = math.exp(self.rng.gauss(0, dispersao))
        return timedelta(seconds=max(1, round(mediana.total_seconds() * fator)))

    def sortear(self, pesos: Mapping[str, float]) -> str:
        return self.rng.choices(list(pesos), weights=list(pesos.values()))[0]

    def _sortear_momento(self) -> datetime:
        dia = self.rng.choices(self._dias, weights=self._pesos_dias)[0]
        hora = self.rng.choices(range(24), weights=p.PESO_HORA)[0]
        return dia + timedelta(hours=hora, seconds=self.rng.randrange(3600))

    def _sortear_solicitante(self) -> Usuario:
        return self.rng.choices(self._solicitantes, weights=self._pesos_solicitantes)[0]

    # --- usuários ---

    def _gerar_usuarios(self) -> None:
        equipe = [papel for papel, quantidade in p.EQUIPE.items() for _ in range(quantidade)]
        papeis = equipe + ["solicitante"] * self.parametros.solicitantes
        cpfs = iter(gerar_cpfs_ficticios(self.rng, self.parametros.solicitantes))
        for n, papel in enumerate(papeis, start=1):
            nome = f"{self.rng.choice(textos.PRIMEIROS_NOMES)} {self.rng.choice(textos.COMPLEMENTOS)}"
            solicitante = papel == "solicitante"
            self.conjunto.usuarios.append(
                Usuario(
                    id=self.criar_id("usuario", n),
                    nome_exibicao=f"{nome} {textos.MARCA}",
                    papel=papel,
                    cpf_ficticio=next(cpfs) if solicitante else None,
                    # .invalid é reservado (RFC 2606): nunca recebe mensagem.
                    email=f"{papel.replace('_', '-')}{n:05d}.{self.lote_id.hex[:8]}@ficticio.invalid",
                    # O DDD 00 não existe.
                    telefone=f"(00) 90000-{n % 10_000:04d}" if solicitante else None,
                    criado_em=self.inicio - timedelta(days=self.rng.randint(1, 60)),
                )
            )
        self._solicitantes = [u for u in self.conjunto.usuarios if u.papel == "solicitante"]
        # Poucas pessoas concentram boa parte dos pedidos.
        self._pesos_solicitantes = [min(self.rng.paretovariate(1.6), 12) for _ in self._solicitantes]
        self.editores = [u for u in self.conjunto.usuarios if u.papel in ("atendente", "revisor")]
        self.revisores = [u for u in self.conjunto.usuarios if u.papel in ("revisor", "gestor")]

    def _ajustar_criacao_dos_usuarios(self) -> None:
        """Parte das contas nasce durante o período, pouco antes do primeiro uso."""
        primeiro_uso: dict[UUID, datetime] = {}
        for registro in (*self.conjunto.conversas, *self.conjunto.solicitacoes):
            atual = primeiro_uso.get(registro.usuario_id, registro.criado_em)
            primeiro_uso[registro.usuario_id] = min(atual, registro.criado_em)
        for usuario in self._solicitantes:
            uso = primeiro_uso.get(usuario.id)
            if uso and self.ocorre(0.6):
                usuario.criado_em = uso - timedelta(minutes=self.rng.randint(5, 3 * 24 * 60))

    # --- chat ---

    def _gerar_conversa(
        self, usuario: Usuario, servico: str, momento: datetime, *, gera_solicitacao: bool = False
    ) -> UUID | None:
        """Cria uma conversa que começa em ``momento`` ou, se gerar solicitação, que termina nele.

        Devolve ``None``, sem criar nada, se a conversa começasse antes do período.
        """
        rodadas = self.rng.choices((1, 2, 3, 4, 5), weights=(38, 30, 18, 9, 5))[0]
        intervalos = [
            (
                self.sortear_duracao(timedelta(seconds=70), 0.7),
                self.sortear_duracao(timedelta(seconds=5), 0.45),
            )
            for _ in range(rodadas)
        ]
        duracao = sum((leitura + latencia for leitura, latencia in intervalos), timedelta())
        ultimo_fim = self.fim - timedelta(minutes=10)
        comeco = momento - duracao if gera_solicitacao else min(momento, ultimo_fim - duracao)
        if comeco < self.inicio:
            return None
        conversa = Conversa(
            id=self.criar_id("conversa", len(self.conjunto.conversas) + 1),
            usuario_id=usuario.id,
            titulo=f"{textos.MARCA} {textos.TITULOS[servico]}",
            tags=[servico],
            criado_em=comeco,
            atualizado_em=comeco + duracao,
        )
        self.conjunto.conversas.append(conversa)
        atual = comeco
        for rodada, (leitura, latencia) in enumerate(intervalos, start=1):
            pergunta_em = atual + leitura
            atual = pergunta_em + latencia
            oferta = gera_solicitacao and rodada == rodadas
            self._gerar_rodada(conversa.id, servico, rodada, pergunta_em, atual, oferta=oferta)
        return conversa.id

    def _gerar_rodada(
        self,
        conversa_id: UUID,
        servico: str,
        rodada: int,
        pergunta_em: datetime,
        resposta_em: datetime,
        *,
        oferta: bool,
    ) -> None:
        bloqueada = not oferta and self.ocorre(p.PROB_GUARDRAIL)
        prob_sem_evidencia = p.PROB_SEM_EVIDENCIA.get(servico, p.PROB_SEM_EVIDENCIA_PADRAO)
        # Bloqueio não é falta de evidência: a métrica G6 conta só as perguntas que foram ao acervo.
        evidencia = None if bloqueada else not self.ocorre(prob_sem_evidencia)
        texto = {
            None: textos.RESPOSTA_BLOQUEADA,
            True: textos.RESPOSTA_COM_FONTE,
            False: textos.RESPOSTA_SEM_FONTE,
        }[evidencia]
        pergunta = Mensagem(
            id=self.criar_id("pergunta", conversa_id, rodada),
            conversa_id=conversa_id,
            papel="usuario",
            conteudo=f"{textos.MARCA} {self.rng.choice(textos.PERGUNTAS[servico])}",
            tags=[servico],
            teve_evidencia=None,
            oferta_solicitacao=False,
            bloqueada_por_guardrail=False,
            criado_em=pergunta_em,
        )
        resposta = Mensagem(
            id=self.criar_id("resposta", conversa_id, rodada),
            conversa_id=conversa_id,
            papel="assistente",
            conteudo=texto,
            tags=[servico],
            teve_evidencia=evidencia,
            oferta_solicitacao=oferta or evidencia is False,
            bloqueada_por_guardrail=bloqueada,
            criado_em=resposta_em,
        )
        self.conjunto.mensagens += [pergunta, resposta]
        if evidencia:
            quantidade = self.rng.choices((1, 2, 3), weights=(55, 33, 12))[0]
            for indice, fonte in enumerate(self.sortear_fontes(servico, quantidade), start=1):
                citacao_id = self.criar_id("citacao", resposta.id, indice)
                self.conjunto.citacoes.append(
                    Citacao(id=citacao_id, mensagem_id=resposta.id, indice=indice, **fonte)
                )
        if not bloqueada and self.ocorre(p.PROB_FEEDBACK):
            positivo = self.ocorre(0.86 if evidencia else 0.4)
            motivos = ("incorreta", "incompleta", "dificil_de_entender") if evidencia else ("sem_fonte",)
            self.conjunto.feedbacks.append(
                Feedback(
                    mensagem_id=resposta.id,
                    avaliacao="positivo" if positivo else "negativo",
                    motivo=None if positivo else self.rng.choice(motivos),
                    criado_em=resposta_em + timedelta(seconds=self.rng.randint(5, 300)),
                )
            )
        self.registrar_execucao("chat", resposta.id, pergunta_em, resposta_em, "concluida")

    def sortear_fontes(self, servico: str, quantidade: int) -> list[dict[str, Any]]:
        """Citações fictícias que apontam para códigos reais do acervo, com os primeiros mais citados.

        O título e a URL continuam marcados como fictícios; o painel (T6) junta pelo código e mostra
        o título oficial do documento quando o acervo foi ingerido.
        """
        numeros: list[int] = []
        while len(numeros) < quantidade:
            numero = self.rng.choices(range(1, 6), weights=(45, 25, 15, 10, 5))[0]
            if numero not in numeros:
                numeros.append(numero)
        return [
            {
                "documento_id": f"{servico}-DOC-{n:03d}",  # código real do acervo (T6 do painel)
                "titulo": f"{textos.MARCA} Documento de teste {n} ({servico})",
                "url": f"https://ficticio.invalid/{servico.lower()}/{n}",
                "trecho": textos.TRECHO,
                "data_acesso": self.inicio.date(),
            }
            for n in numeros
        ]

    def registrar_execucao(
        self, alvo: str, alvo_id: UUID, inicio: datetime, fim: datetime, status: str
    ) -> None:
        entrada = self.rng.randint(1_500, 6_000)
        saida = self.rng.randint(150, 900) if status == "concluida" else 0
        self.conjunto.execucoes.append(
            ExecucaoIA(
                id=self.criar_id("execucao", len(self.conjunto.execucoes) + 1),
                alvo=alvo,
                alvo_id=alvo_id,
                status=status,
                modelo=_MODELO_SIMULADO,
                prompt_versao=_PROMPT_SIMULADO,
                tokens_entrada=entrada,
                tokens_saida=saida,
                # Preço inventado, só para o indicador de custo ter dado.
                custo_usd=round(entrada * 5e-7 + saida * 3e-6, 6),
                latencia_ms=round((fim - inicio).total_seconds() * 1000),
                iniciado_em=inicio,
                concluido_em=fim,
            )
        )

    # --- solicitações ---

    def _gerar_solicitacao(self, momento: datetime) -> None:
        c = self.conjunto
        usuario = self._sortear_solicitante()
        pesos = {
            codigo: p.PESO_SOLICITACAO.get(codigo, p.PESO_SOLICITACAO_PADRAO) for codigo in self.servicos
        }
        servico = self.sortear(pesos)
        conversa_id = None
        if len(c.conversas) < self.parametros.conversas and self.ocorre(p.PROB_SOLICITACAO_VEM_DO_CHAT):
            # O feedback sai até 5 minutos depois da resposta, ainda antes da solicitação.
            fim_conversa = momento - timedelta(minutes=self.rng.randint(6, 30))
            conversa_id = self._gerar_conversa(usuario, servico, fim_conversa, gera_solicitacao=True)
        numero = len(c.solicitacoes) + 1
        self._protocolos_no_ano[momento.year] += 1
        pedido = self.rng.choice(textos.PEDIDOS.get(servico, textos.PEDIDO_PADRAO))
        detalhe = self.rng.choice(textos.DETALHES)
        solicitacao = Solicitacao(
            id=self.criar_id("solicitacao", numero),
            protocolo=f"SEPLAG-{momento.year}-{self._protocolos_no_ano[momento.year]:06d}",
            usuario_id=usuario.id,
            servico_codigo=servico,
            descricao=f"{textos.MARCA} {pedido} {detalhe}",
            situacao="recebida",
            prazo=None,
            prazo_sla=somar_dias_uteis(momento.date(), self.servicos[servico].sla_revisao_dias_uteis),
            responsavel_id=None,
            conversa_id=conversa_id,
            criado_em=momento,
            atualizado_em=momento,
        )
        c.solicitacoes.append(solicitacao)
        _Andamento(self, solicitacao, usuario).simular()


class _Andamento:
    """Percorre a máquina de estados de uma solicitação até uma situação final ou até o fim do período."""

    def __init__(self, gerador: _Gerador, solicitacao: Solicitacao, usuario: Usuario) -> None:
        self.g = gerador
        self.s = solicitacao
        self.usuario = usuario
        self.agora = solicitacao.criado_em
        self.servico = gerador.servicos[solicitacao.servico_codigo]
        self.respostas: list[VersaoResposta] = []
        self.pedidos: list[PedidoComplementacao] = []
        self.erros = 0
        self.devolucoes = 0
        self.orientador: Usuario | None = None
        self._gravar_transicao(None, "recebida", usuario)

    def simular(self) -> None:
        # Cada etapa devolve False quando o próximo passo cairia depois do fim do período.
        etapas = {
            "recebida": self._recebida,
            "em_processamento": self._em_processamento,
            "erro_processamento": self._erro_processamento,
            "aguardando_complementacao": self._aguardando_complementacao,
            "aguardando_revisao": self._aguardando_revisao,
            "em_correcao": self._em_correcao,
        }
        while self.s.situacao not in p.SITUACOES_FINAIS and etapas[self.s.situacao]():
            pass
        for resposta in self.respostas:
            resposta.conteudo["situacao"] = resposta.situacao
        self.g.conjunto.respostas += self.respostas
        self.g.conjunto.pedidos_complementacao += self.pedidos

    def _avancar(self, quando: datetime) -> bool:
        if quando >= self.g.fim:
            return False
        self.agora = quando
        return True

    def _gravar_transicao(
        self, de: str | None, para: str, ator: Usuario | None, motivo: str | None = None
    ) -> None:
        self.g.conjunto.historico.append(
            Transicao(
                solicitacao_id=self.s.id,
                de=de,
                para=para,
                ator_id=ator.id if ator else None,
                ator_papel=ator.papel if ator else "sistema",
                motivo=motivo,
                automatica=ator is None,
                ocorrido_em=self.agora,
            )
        )

    def _mudar(self, para: str, ator: Usuario | None = None, motivo: str | None = None) -> None:
        de = self.s.situacao
        if (de, para) not in p.TRANSICOES_PERMITIDAS:
            raise RuntimeError(f"transição não permitida: {de} para {para}")
        self._gravar_transicao(de, para, ator, motivo)
        self.s.situacao = para
        self.s.atualizado_em = self.agora

    def _prever_sistema(self, mediana: timedelta) -> datetime:
        """Quase sempre rápido; às vezes o pedido fica parado até a rotina diária."""
        if self.g.ocorre(p.PROB_ESPERA_ROTINA_DIARIA):
            return proxima_rotina_diaria(self.agora)
        return self.agora + self.g.sortear_duracao(mediana, 0.5)

    def _recebida(self) -> bool:
        if self.g.ocorre(p.PROB_CANCELA_NO_INICIO):
            if not self._avancar(self.agora + self.g.sortear_duracao(timedelta(minutes=2), 0.5)):
                return False
            self._mudar("cancelada", self.usuario, "Cancelada pelo solicitante.")
            return True
        if not self._avancar(self._prever_sistema(timedelta(seconds=20))):
            return False
        self._mudar("em_processamento")
        return True

    def _em_processamento(self) -> bool:
        inicio = self.agora
        fim = self._prever_sistema(timedelta(seconds=75))
        # A espera pela rotina diária não é tempo de modelo.
        duracao = min(fim - inicio, self.g.sortear_duracao(timedelta(seconds=40), 0.4))
        if not self._avancar(fim):
            return False
        falhou = self.erros < p.MAX_ERROS and self.g.ocorre(p.PROB_ERRO_PROCESSAMENTO)
        status = "erro" if falhou else "concluida"
        self.g.registrar_execucao("processar_solicitacao", self.s.id, fim - duracao, fim, status)
        if falhou:
            self.erros += 1
            self._mudar("erro_processamento", motivo="Falha técnica simulada.")
            return True
        probabilidade = (
            p.PROB_COMPLEMENTACAO_REPETIDA
            if self.pedidos
            else p.PROB_COMPLEMENTACAO.get(self.s.servico_codigo, p.PROB_COMPLEMENTACAO_PADRAO)
        )
        if len(self.pedidos) < p.MAX_COMPLEMENTACOES and self.g.ocorre(probabilidade):
            self._pedir_complementacao(None, textos.DOCUMENTO_AUSENTE)
            return True
        # RN10: sem orientação nova, a versão da IA mantém o último editor. Senão, ele poderia aprová-la.
        anterior = self.respostas[-1].editado_por if self.respostas else None
        self._criar_resposta("ia", self.orientador.id if self.orientador else anterior)
        self.orientador = None
        self._mudar("aguardando_revisao")
        return True

    def _erro_processamento(self) -> bool:
        if not self._avancar(self._prever_sistema(timedelta(minutes=8))):
            return False
        self._mudar("em_processamento", motivo="Nova tentativa.")
        return True

    def _pedir_complementacao(self, ator: Usuario | None, pendencia: tuple[str, str]) -> None:
        codigo, descricao = pendencia
        prazo = self.servico.complementacao
        self.s.prazo = prazo.vencimento(self.agora)
        self.s.pendencias = [
            {
                "codigo": codigo,
                "descricao": descricao,
                "prazo": self.s.prazo.isoformat(),
                "fonte_prazo": None if prazo.fonte is None else dict(prazo.fonte),
                "prazo_interno_simulacao": prazo.prazo_interno_simulacao,
            }
        ]
        self.pedidos.append(
            PedidoComplementacao(
                id=self.g.criar_id("pedido", self.s.id, len(self.pedidos) + 1),
                solicitacao_id=self.s.id,
                pendencias=self.s.pendencias,
                mensagem=textos.PEDIDO_DA_EQUIPE if ator else None,
                ator_id=ator.id if ator else None,
                registrado_em=self.agora,
            )
        )
        self._mudar("aguardando_complementacao", ator, descricao)

    def _aguardando_complementacao(self) -> bool:
        assert self.s.prazo is not None
        vencimento = inicio_do_dia(self.s.prazo + timedelta(days=1))
        desfecho = self.g.sortear(p.DESFECHO_COMPLEMENTACAO)
        quando = self.agora + self.g.sortear_duracao(timedelta(days=2.5), 0.8)
        if desfecho == "ignora" or quando >= vencimento:
            if not self._avancar(proxima_rotina_diaria(vencimento)):
                return False
            self._mudar("cancelada_por_decurso", motivo="Prazo de complementação vencido.")
            return True
        if not self._avancar(quando):
            return False
        if desfecho == "cancela":
            self._mudar("cancelada", self.usuario, "Cancelada pelo solicitante.")
            return True
        self.pedidos[-1].resposta = textos.COMPLEMENTO
        self.pedidos[-1].respondido_em = self.agora
        self.s.prazo = None
        self.s.pendencias = []
        # Simulação: o prazo de revisão recomeça quando o pedido fica completo.
        self.s.prazo_sla = somar_dias_uteis(self.agora.date(), self.servico.sla_revisao_dias_uteis)
        self._mudar("em_processamento", self.usuario, "Dados complementados.")
        return True

    def _aguardando_revisao(self) -> bool:
        atual = self.respostas[-1]
        # RN10: quem editou por último não decide.
        aptos = [r for r in self.g.revisores if r.id != atual.editado_por]
        responsavel = next((r for r in aptos if r.id == self.s.responsavel_id), None)
        revisor = responsavel or self.g.rng.choice(aptos)
        if self.s.responsavel_id is None and not self.g.ocorre(p.PROB_SEM_RESPONSAVEL):
            self.s.responsavel_id = revisor.id
        mediana = timedelta(hours=14) * p.FATOR_TEMPO_REVISAO.get(self.s.servico_codigo, 1.0)
        if not self._avancar(somar_tempo_util(self.agora, self.g.sortear_duracao(mediana, 0.85))):
            return False
        self.s.responsavel_id = revisor.id
        decisao = self.g.sortear(p.DECISAO_REVISAO)
        sem_complementar = len(self.pedidos) >= p.MAX_COMPLEMENTACOES
        if self.devolucoes >= p.MAX_DEVOLUCOES or (decisao == "complementar" and sem_complementar):
            decisao = "aprovar"
        if decisao == "complementar":
            # Pedir dados é ação de quem edita a minuta (docs/01 §5), não uma decisão de revisão.
            atual.situacao = "aguardando_complementacao"
            editor = self.g.rng.choice(self.g.editores)
            self._pedir_complementacao(editor, self.g.rng.choice(textos.PENDENCIAS_DA_EQUIPE))
            return True
        justificativa = None if decisao == "aprovar" else self.g.rng.choice(textos.JUSTIFICATIVAS[decisao])
        self._registrar_revisao(atual, decisao, revisor, justificativa)
        if decisao == "aprovar":
            # Aprovar e publicar acontecem na mesma transação (docs/01 §10).
            self._mudar("aprovada", revisor)
            self._mudar("respondida", motivo="Resposta aprovada publicada.")
            atual.situacao = "respondida"
            atual.publicado_em = self.agora
            return True
        self.devolucoes += 1
        if decisao == "reprovar":
            atual.situacao = "reprovada"
            self._mudar("reprovada", revisor, justificativa)
            self._mudar("em_correcao", motivo="Automática após a reprovação.")
        else:
            atual.situacao = "em_correcao"
            self._mudar("em_correcao", revisor, justificativa)
        return True

    def _registrar_revisao(
        self, resposta: VersaoResposta, decisao: str, revisor: Usuario, justificativa: str | None
    ) -> None:
        self.g.conjunto.revisoes.append(
            Revisao(
                id=self.g.criar_id("revisao", resposta.id),
                resposta_id=resposta.id,
                versao=resposta.versao,
                decisao=decisao,
                revisor_id=revisor.id,
                justificativa=justificativa,
                decidido_em=self.agora,
            )
        )
        resposta.conteudo["revisao"] = {
            "decisao": {"aprovar": "aprovada", "reprovar": "reprovada", "corrigir": "correcao"}[decisao],
            "revisor_id": str(revisor.id),
            "data": self.agora.isoformat(),
            "justificativa": justificativa,
            "versao_aprovada": resposta.versao if decisao == "aprovar" else None,
        }

    def _em_correcao(self) -> bool:
        editor = self.g.rng.choice(self.g.editores)
        duracao = self.g.sortear_duracao(timedelta(hours=4), 0.7)
        if not self._avancar(somar_tempo_util(self.agora, duracao)):
            return False
        if self.g.ocorre(p.PROB_EDICAO_MANUAL):
            self._criar_resposta("edicao_humana", editor.id)
            self._mudar("aguardando_revisao", editor, "Edição concluída.")
        else:
            self.orientador = editor
            self._mudar("em_processamento", editor, "Nova minuta pedida à IA.")
        return True

    def _criar_resposta(self, origem: str, editor_id: UUID | None) -> None:
        versao = len(self.respostas) + 1
        fontes = [
            {"indice": indice, **fonte, "data_acesso": fonte["data_acesso"].isoformat()}
            for indice, fonte in enumerate(self.g.sortear_fontes(self.s.servico_codigo, 1), start=1)
        ]
        self.respostas.append(
            VersaoResposta(
                id=self.g.criar_id("versao", self.s.id, versao),
                solicitacao_id=self.s.id,
                versao=versao,
                conteudo={
                    "schema_version": "1.0",
                    "protocolo": self.s.protocolo,
                    "categoria": self.s.servico_codigo,
                    "dados_extraidos": {},
                    "verificacoes": [],
                    "fontes": fontes,
                    "pendencias": [],
                    "alertas": [],
                    "resultado_proposto": "orientacao_fornecida",
                    "minuta_resposta": textos.MINUTA,
                    "campos_publicos": ["protocolo", "categoria", "minuta_resposta", "fontes"],
                    "versao": versao,
                },
                origem=origem,
                editado_por=editor_id,
                situacao="aguardando_revisao",
                publicado_em=None,
                criado_em=self.agora,
            )
        )
