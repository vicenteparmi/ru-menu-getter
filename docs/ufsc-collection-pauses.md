# Pausas de coleta por RU

Cada rotina ativa do Getter consulta a configuração `menus/{cidade}/rus/{ru}/collectionPauses` antes de coletar ou publicar. Não há job adicional: a checagem roda junto da coleta, sem depender de cache diário ou semanal. São entradas nomeadas com `startDate` e `endDate` em YYYY-MM-DD e `reason` opcional. As datas são inclusivas no calendário de Brasília. Quando toda a fonte que seria consultada está em pausa, a coleta é pulada. Se a fonte é compartilhada por vários restaurantes, ela pode continuar sendo consultada pelas unidades abertas, mas nenhum cardápio novo é gravado para o RU em pausa. Fora da pausa, a coleta volta automaticamente conforme a agenda normal, sem publicar dias pausados em lotes. Um nó ausente significa que não há pausas; falhas de leitura e configuração inválida impedem a publicação, sem adivinhar o estado do RU.

**Antes de disponibilizar o coletor atualizado**, cadastre as três pausas iniciais da UFSC em [ufsc-collection-pauses-migration.json](ufsc-collection-pauses-migration.json). É um mapa de caminhos para um PATCH da raiz, não um arquivo para substituir a raiz. Verifique os registros existentes antes de gravar, preserve outras pausas e confirme a leitura com as credenciais usadas pelo workflow antes do deploy. Não há gravação automática neste código.

Um dry-run sem credenciais não consulta as pausas e informa essa limitação. Para simulá-las sem rede, salve apenas o mapa de um RU (por exemplo, `{"manutencao":{"startDate":"2026-12-21","endDate":"2027-02-21"}}`) em um arquivo e use:

```sh
python RU-AI-GETTER/collect_weekly_menus.py trindade --date 2026-12-21 --pause-config pausa.json
```

O aviso ao público no catálogo é independente da pausa; ela não liga, altera nem apaga o banner ou cardápios já publicados. O app segue ouvindo o Firebase normalmente. Nenhuma alteração no app ou novo APK é necessária. Para a Trindade, a [UFSC confirmou fechamento de 21/12 a 21/02 e atendimento no CCA](https://noticias.ufsc.br/2026/12/restaurante-universitario-ru-da-trindade-fecha-temporariamente-para-manutencao/). Se o aviso for publicado pelo script de avisos, retire-o ao fim do período; o script não o apaga automaticamente.

Para UFABC, UFU, UFES, Jaguarão e UFC, a rotina diária também sincroniza os avisos de recesso cadastrados em `collectionPauses`. Uma entrada pode ter `notice: {"title": "...", "content": "..."}`. Use `pauseCollection: false` para um aviso de horário especial ou informativo, quando a busca deve continuar. Entradas antigas sem esse campo continuam suspendendo a coleta. A rotina diária retira os avisos que publicou ao fim do período e preserva outros avisos ativos. As datas confirmadas de 2026/2027 são cadastradas uma única vez por RU, sem repor entradas removidas no Firebase.
