# RU Menu Getter and Data Analysis

Este projeto automatiza o processo de obtenção de cardápios diários de vários restaurantes universitários (RUs) e realiza análise de dados sobre os dados coletados. Os dados são então enviados para o Firebase para serem utilizados no aplicativo CampusDine.

Mais informações sobre o aplicativo podem ser encontradas na [página oficial do CampusDine](https://vicx.dev.br/campusdine/).

## Coletores em produção

Os horários e gatilhos vigentes estão nos arquivos do GitHub Actions. Os
coletores escrevem os cardápios no Firebase Realtime Database; o CampusDine
consome esses dados sem precisar de uma nova versão do app.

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

### Análise de Dados

Este fluxo de trabalho pode ser acionado manualmente para realizar análise de dados nos cardápios arquivados.

- **Configuração**: [`.github/workflows/data_analysis.yml`](.github/workflows/data_analysis.yml)
- **Script**: [`data_analysis.py`](data_analysis.py)

## Uso

### Fluxos de Trabalho do GitHub Actions

- **Atualização de Cardápio Diário**: Este fluxo de trabalho é executado duas vezes por dia (00:00 e 12:00 UTC) para buscar e arquivar os cardápios diários.
  - Configuração: [`.github/workflows/daily_menu.yml`](.github/workflows/daily_menu.yml)

- **Análise de Dados**: Este fluxo de trabalho pode ser acionado manualmente para realizar análise de dados.
  - Configuração: [`.github/workflows/data_analysis.yml`](.github/workflows/data_analysis.yml)

## Requisitos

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

- Ruby 3.4.1
- Gems: nokogiri, firebase, google-cloud-firestore
- Python (para análise de dados)
- Docker (para o container UFRGS)

## Variáveis de Ambiente

As seguintes variáveis de ambiente são necessárias para os scripts e fluxos de trabalho:

- `FIREBASE_KEY`: Chave secreta do Firebase.
- `BASE_URL`: URL base do Firebase.
- `GCLOUD_PROJECT_ID`: ID do projeto Google Cloud.
- `GCLOUD_ADMIN`: Credenciais de administrador do Google Cloud.
- `SERVICE_ACCOUNT_CREDENTIALS`: Credenciais de conta de serviço para o Google Cloud.

## Contribuindo

Contribuições são bem-vindas! Por favor, abra uma issue ou envie um pull request para quaisquer alterações.

## Licença

A licença deste projeto está disponível no arquivo [LICENSE](LICENSE).

### Verificação de mudanças

UFPR e UFABC rodam em jobs independentes. A UFABC tenta a origem oficial com
retentativas limitadas, sem proxies públicos. Não trate uma falha de rede como
fechamento. Teste mudanças de parser com as amostras do repositório e evite
gravar dados no Firebase durante a revisão.

### UFPR: cadeia TLS corrigida

A UFPR usa agora um cliente com a cadeia de certificados completa e validada,
sem proxies públicos. Cada data fica associada à sua própria tabela e todo
upload é verificado por releitura. Veja [UFPR/README.md](UFPR/README.md) para
a origem do certificado intermediário e os comandos de validação/execução.
