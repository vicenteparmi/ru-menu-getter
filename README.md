<p align="center">
  <img src="docs/images/campusdine-icon.png" width="88" height="88" alt="Ícone do CampusDine">
</p>

<h1 align="center">CampusDine · RU Menu Getter</h1>

<p align="center">
  Coleta automática de cardápios de restaurantes universitários para o CampusDine.
</p>

<p align="center">
  <a href="https://vicx.dev.br/campusdine/">Site oficial</a> ·
  <a href="https://apps.apple.com/br/app/campusdine/id6744540822">App Store</a> ·
  <a href="https://play.google.com/store/apps/details?id=com.parmigiani.vicente.campusdine">Google Play</a>
</p>

## Como funciona

1. O GitHub Actions executa os coletores nos horários definidos por instituição.
2. Os coletores consultam as fontes oficiais e publicam os cardápios no Firebase Realtime Database.
3. O CampusDine lê os cardápios publicados e os exibe no app sem exigir uma nova versão.

<p align="center">
  <img src="docs/images/campusdine-preview.png" width="250" alt="Tela do CampusDine mostrando o cardápio de almoço do RU Centro e Ecoville">
  <br>Cardápio do RU Centro e Ecoville no CampusDine
</p>

## Coletores em produção

Cada workflow define os horários e gatilhos do coletor correspondente.

| Origem | Entrada | Workflow |
| --- | --- | --- |
| UFPR | [UFPR.rb](UFPR.rb) | [Daily menu update](.github/workflows/daily_menu.yml) |
| UFABC | [UFABC.rb](UFABC.rb) | [Daily menu update](.github/workflows/daily_menu.yml) |
| UTFPR | [UTFPR/main.py](UTFPR/main.py) | [Daily menu update](.github/workflows/daily_menu.yml) |
| UFSC | [collect_weekly_menus.py](RU-AI-GETTER/collect_weekly_menus.py) | [UFSC menu update](.github/workflows/southern_menus.yml) |
| Unicamp | [UNICAMP.rb](UNICAMP.rb) | [Unicamp menu update](.github/workflows/unicamp_menu.yml) |
| UFC | [UFC.py](UFC.py) | [UFC Fortaleza menu update](.github/workflows/ufc_menu.yml) |
| UFV | [UFV.py](UFV.py) | [UFV menu update](.github/workflows/ufv_menu.yml) |
| Universidade de Coimbra | [UPCOIMBRA.py](UPCOIMBRA.py) | [UPCoimbra menu update](.github/workflows/upcoimbra_menu.yml) |

As [pausas de coleta](docs/ufsc-collection-pauses.md) são cadastradas por RU no
Firebase. Não são o mesmo que os avisos do app. O intervalo de pausa não remove
cardápios já publicados nem inventa refeições: mantenha as datas e os horários
confirmados pela fonte oficial.

### Ferramentas legadas

O container da [UFRGS](UFRGS/README.md), os antigos arquivadores
[movedata.rb](movedata.rb) e [movedata_today.rb](movedata_today.rb), o diretório
experimental `new/` e o utilitário interativo [RU-AI-GETTER/main.py](RU-AI-GETTER/main.py)
não são entradas agendadas nos workflows atuais do GitHub. A coleta agendada
da UFSC usa a entrada semanal da tabela acima. Não dispare uploads desses
utilitários para conferir uma pausa: eles não fazem parte desse fluxo.

### Unicamp (Campinas, Limeira e Piracicaba)

[`UNICAMP.rb`](UNICAMP.rb) lê as páginas oficiais sem IA. O workflow independente
[`unicamp_menu.yml`](.github/workflows/unicamp_menu.yml) executa domingo às 12h,
segunda às 9h e 11h, terça e quinta às 9h (America/Sao_Paulo), ou manualmente
com `gh workflow run unicamp_menu.yml`. Reaproveita `BASE_URI` e `SECRET`;
o workflow legado pode permanecer desativado.

```sh
ruby test_unicamp.rb
ruby UNICAMP.rb --dry-run --campus campinas --output campinas.json
ruby UNICAMP.rb --dry-run --campus regional --output regional.json
# Com BASE_URL e FIREBASE_KEY configuradas: grava e relê cada cardápio.
ruby UNICAMP.rb --campus campinas
```

Campinas e os campi regionais rodam em jobs independentes. Falhas de uma data
são registradas sem impedir outras datas válidas; após gravar os dados válidos,
a execução retorna erro se houve qualquer falha parcial, mantendo o alerta
visível no Actions. Não se substituem cardápios de datas com falha de coleta.

Em Campinas, se uma indicação de restaurantes faltar em um dos cartões
padrão/vegano, usa-se a indicação explícita do cartão par para a mesma refeição
e data. Indicações divergentes, desconhecidas ou ausentes nos dois cartões
continuam sendo rejeitadas. Os testes incluem o HTML real de 28/10/2026 que
provocava a interrupção. Nenhuma alteração no CampusDine é necessária.

### UFV — Viçosa, sem IA

[`UFV.py`](UFV.py) consulta o JSON usado pelo calendário público da UFV,
sem Gemini, navegador ou dependências externas (Python 3.11+).

```sh
# Somente coleta/validação; gravação é sempre explícita.
python UFV.py --start 2026-10-29 --days 14 --output ufv-menus.json
BASE_URL=https://seu-firebase.firebaseio.com FIREBASE_KEY=... python UFV.py --upload
python -m unittest discover -s tests -p 'test_ufv.py' -v
```

O workflow independente [`ufv_menu.yml`](.github/workflows/ufv_menu.yml) executa
a UFV duas vezes por dia (00:00 e 12:00 UTC), ou manualmente com
`gh workflow run ufv_menu.yml`, reaproveitando `BASE_URI` e `SECRET`.
Em pull requests e pushes de desenvolvimento, somente os testes locais são executados.
Alterações integradas à main também publicam e verificam os dados UFV, incluindo
os avisos de unidades sem cardápio.
A coleta começa no dia atual em America/Sao_Paulo e busca 14 dias.
O portal responde por **HTTP**; HTTPS retorna 403. Envia-se apenas a data
ao portal, sem credenciais. O Firebase é acessado exclusivamente por HTTPS.

O catálogo fica em `menus/ufv-vicosa/rus/{ru-i,ru-ii,ru-iii}`; unidades com refeições publicadas no intervalo são cadastradas. O RU I também
é cadastrado, sem cardápios, com status de manutenção e aviso “Fechado para reforma”,
conforme https://dal.ufv.br/horarios-ru/. O aviso informa a transferência das refeições
para o RU III/Multiuso. Configurações e avisos já mantidos pelos administradores são
preservados. Se o RU I voltar a ter cardápio na fonte, o aviso não será inicializado
para um cadastro novo; um aviso existente deve ser revisado pelo administrador.
Uma refeição com rótulo compartilhado é distribuída somente às unidades
explicitamente indicadas, em cada data. Refeitórios ou refeições desconhecidos
interrompem a coleta antes de qualquer escrita.

Cada dia usa `[café, almoço, jantar]`, `weekday` em português e `timestamp`
em segundos, no caminho `archive/menus/ufv-vicosa/rus/{ru}/menus/{data}` que
o CampusDine (`vicenteparmi/ru`) já lê. Períodos sem serviço usam
`Sem refeições disponíveis`. Datas sem publicação são ignoradas; em datas
publicadas, a ausência de uma unidade conhecida é representada sem refeições.
Itens mantêm categorias, observações e indicações de alergênicos da fonte.

Uma atualização atômica e restrita a UFV grava catálogo e cardápios. Metadados
existentes e outras universidades/datas são preservados. Cada cardápio gravado
é relido para verificação. Novas unidades entram como `beta` e `isNew`.
Não é necessária alteração nem nova versão do CampusDine para listar a UFV.

## Análise de dados

O [workflow de análise](.github/workflows/data_analysis.yml) pode ser executado
manualmente no GitHub Actions. Ele usa [data_analysis.py](data_analysis.py) para
analisar os cardápios arquivados.

## Desenvolvimento local

O [workflow de testes](.github/workflows/collector_tests.yml) usa Python 3.11
e Ruby 3.4.1 e lista as dependências de cada suíte. As dependências Ruby do
projeto estão no [Gemfile](Gemfile), e o [container da UFRGS](UFRGS/README.md)
usa Docker.

Os jobs de coleta que publicam no Firebase mapeiam os secrets `BASE_URI` e
`SECRET` para as variáveis `BASE_URL` e `FIREBASE_KEY`. O workflow de
análise usa `SERVICE_ACCOUNT_CREDENTIALS`. Consulte o workflow correspondente
para conferir a configuração de cada job.

## Contribuindo

Abra uma issue para relatar um problema ou envie um pull request com a correção.
Para mudanças de parser, teste com as amostras do repositório e use os modos
locais de validação que não gravam no Firebase.

UFPR e UFABC rodam em jobs independentes. A UFABC tenta a origem oficial com
retentativas limitadas, sem proxies públicos. Falhas de rede não indicam
fechamento do restaurante.

O coletor da UFPR valida a cadeia TLS, associa cada data à sua tabela e confere
cada gravação por releitura. Veja a [documentação da UFPR](UFPR/README.md) para
a origem do certificado intermediário e os comandos de validação.

## Licença

Este repositório usa a [licença MIT](LICENSE).
