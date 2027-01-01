# Ottimizzazione della Gestione Ordini per FastDrop S.r.l.

## 1. Contesto e obiettivi

FastDrop S.r.l. è un’azienda italiana specializzata nella consegna rapida di prodotti alimentari e di largo consumo. Con l'espansione del canale e-commerce e un aumento consistente degli ordini giornalieri, FastDrop si trova nella necessità di rivedere l’architettura del proprio sistema di gestione ordini.
Il progetto migra la gestione ordini su **Amazon DynamoDB**, database NoSQL gestito, scalabile e a bassa latenza, con questi obiettivi:

- gestire gli ordini in tempo reale con alte prestazioni;
- garantire disponibilità continua anche nei picchi (promozioni, festività);
- scalare automaticamente per adattarsi alle variazioni di carico;
- mantenere sotto controllo i costi;
- permettere un'analisi rapida attraverso la generazione di report.

## 2. Requisiti di business e tecnici

| Requisito di business | Come lo soddisfa la soluzione                                                                                                                                            |
|---|--------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Disponibilità continua | DynamoDB è un servizio gestito e replicato su più zone di disponibilità, senza server da amministrare.                                                                   |
| Riduzione della latenza | Le query operative e il report usano la chiave primaria o un indice (`get_item`, `query`). Unica eccezione: `get_all_orders()` usa `scan` per la dimostrazione (vedi sezione 8). |
| Tracciabilità completa | Ogni ordine ha un ID univoco e si consulta per ID, per cliente, per stato e per intervallo di date.                                                                      |
| Elasticità | La capacità deve adattarsi al traffico, per cui usa un billing-mode on-demand.                                                                                           |
| Efficienza operativa | Il cambio di stato è una singola `update_item` sull'ID dell'ordine. Un indice dedicato elenca gli ordini per stato.                                                      |
| Controllo dei costi | On-demand: si paga solo l'uso reale, senza capacità riservata inutilizzata.                                                                                              |
| Analisi rapida | Il report giornaliero o per periodo conta gli ordini creati e somma i totali per stato interrogando l'indice. Le somme vengono calcolate lato applicativo. |

## 3. Metodo di progettazione

In DynamoDB lo schema si progetta a partire dalle **query** (access pattern), non dalle entità come in un database relazionale. 
</br>Il processo seguito:
1. elencare le query necessarie;
2. scegliere Partition Key (PK) e Sort Key (SK) della tabella;
3. aggiungere gli indici secondari globali (GSI) per le query non coperte dalla chiave primaria.

## 4. Access pattern

| ID   | Access pattern                                                          | Operazione | Risolto da         | Script |
|------|-------------------------------------------------------------------------|---|--------------------|---|
| AP1  | Visualizzazione del dettaglio di un ordine (dato l'ID)                  | `get_item` su PK + SK | Tabella principale | `03_crud_orders.py` |
| AP2  | Visualizzazione stato di avanzamento di un ordine (dato l'ID), con data di spedizione o annullamento           | `get_item` su PK + SK | Tabella principale       | `04_query_orders.py` |
| AP3  | Visualizzazione ordini di un cliente in un intervallo di date           | `query` su GSI + `between` su `GSI1SK` | `OrdersByCustomer` | `04_query_orders.py` |
| AP4  | Visualizzazione ordini di un cliente in un certo stato (nello script: da spedire)                  | `query` su GSI + filtro sullo stato | `OrdersByCustomer` | `04_query_orders.py` |
| AP5  | Visualizzazione ordini in un certo stato (es. da spedire)               | `query` su GSI | `OrdersByStatus`   | `04_query_orders.py` |
| AP6  | Visualizzazione ordini di un cliente                                    | `query` su GSI | `OrdersByCustomer` | `04_query_orders.py` |
| AP7  | Creazione di un ordine                                                  | `put_item` condizionale | Tabella principale       | `03_crud_orders.py` |
| AP8  | Cambio di stato di un ordine                                            | `update_item` condizionale | Tabella principale       | `03_crud_orders.py` |
| AP9  | Annullamento o eliminazione di un ordine                                | `update_item` / `delete_item` | Tabella principale       | `03_crud_orders.py` |
| AP10 | Visualizzazione ordini in un certo stato in un intervallo di date (di creazione; nello script: da spedire)      | `query` su GSI + `between` su `GSI2SK` | `OrdersByStatus`   | `04_query_orders.py` |
| AP11 | Report per periodo: numero di ordini creati e totale in euro per stato        | una `query` per stato su GSI + `between` su `GSI2SK`, poi somma in Python | `OrdersByStatus`   | `05_report.py` |
| AP12 | Visualizzazione di tutti gli ordini (solo dimostrativo)                 | `scan` con paginazione | Tabella principale | `03_crud_orders.py` |

## 5. Modello dati

### 5.1 Tabella principale

La tabella principale sarà la tabella: `Orders`.

| Attributo | Ruolo | Formato | Esempio |
|---|---|---|---|
| `PK` | Partition Key | `ORDER#<order_id>` (UUID) | `ORDER#f3107a1a-ab19-5900-a47d-0cc6f45fe420` |
| `SK` | Sort Key | valore fisso `METADATA` | `METADATA` |

**Motivazioni**

- **PK = ordine:** ogni ordine ha una chiave propria. Con `put_item` e la condizione `attribute_not_exists(PK) AND attribute_not_exists(SK)`, il database rifiuta un secondo inserimento con la stessa chiave composta. Poiché nel modello `PK` deriva dall’`order_id` e `SK` è sempre `METADATA`, questo impedisce di inserire due ordini con lo stesso ID secondo lo schema adottato.
- **SK fissa `METADATA`:** forma la chiave composta, in aggiunta all'UUID (PK + SK). Con un solo item per ordine, la Sort Key non deve distinguere elementi, ma ha un valore fisso. È una convenzione dei modelli con unica tabella (in questo progetto i prodotti restano annidati nell'ordine, quindi la SK vale sempre `METADATA`).

### 5.2 Indice secondario globale `OrdersByCustomer`

| Attributo | Ruolo | Formato | Esempio |
|---|---|---|---|
| `GSI1PK` | Partition Key dell'indice | `CUSTOMER#<customer_id>` | `CUSTOMER#C001` |
| `GSI1SK` | Sort Key dell'indice | `<created_at>#<order_id>` | `2026-03-10T09:15:00Z#f3107a1a-ab19-5900-a47d-0cc6f45fe420` |

- **Scopo:** la tabella base si interroga per ID ordine. L'indice permette di chiedere "tutti gli ordini di un cliente" e, poiché la `GSI1SK` inizia con la data, di limitare la ricerca a un intervallo di date.
- **Data in formato ISO 8601:** le date scritte come `2026-03-10T09:15:00Z` si ordinano correttamente anche come testo. Gli ordini del cliente risultano in ordine cronologico.
- **Projection `ALL`:** l'indice contiene una copia di tutti gli attributi, quindi una query sull'indice restituisce l'ordine completo senza una seconda lettura. 

### 5.3 Indice secondario globale `OrdersByStatus`

| Attributo | Ruolo | Formato | Esempio |
|---|---|---|---|
| `GSI2PK` | Partition Key dell'indice | nome dello stato | `IN_ATTESA_SPEDIZIONE` |
| `GSI2SK` | Sort Key dell'indice | `<created_at>#<order_id>` | `2026-03-10T09:15:00Z#f3107a1a-ab19-5900-a47d-0cc6f45fe420` |

- **Scopo:** "tutti gli ordini in un certo stato", query comune nella gestione di ordini e magazzini. Poiché `GSI2SK` inizia con la data, lo stesso indice permette anche di limitare la ricerca a un giorno o a un intervallo di date e di costruire il report di conseguenza.
- **Projection `ALL`:** come per l'altro indice.
- **Attenzione:** `GSI2PK` è una copia dello stato, quindi quando lo stato cambia vanno aggiornati **entrambi** gli attributi, `status` e `GSI2PK` (lo fa `update_order_status`).

### 5.4 Attributi dell'ordine

| Attributo | Tipo | Note |
|---|---|---|
| `customer_id` | Stringa | Es. `C001` o `C00123`: lettera C, due zeri e un numero che non inizia con zero (regola definita in `config.py`) |
| `order_id` | Stringa | UUID, es. `f3107a1a-ab19-5900-a47d-0cc6f45fe420` |
| `created_at` | Stringa | Data/ora ISO 8601 UTC |
| `status` | Stringa | Nome di uno stato di `StatoOrdine` (vedi 5.5) |
| `shipped_at` | Stringa (opzionale) | Data/ora di spedizione: presente solo se l'ordine è stato messo in spedizione |
| `canceled_at` | Stringa (opzionale) | Data/ora di annullamento: presente solo se l'ordine è stato annullato |
| `products` | Lista di mappe | `product_code`, `name`, `quantity`, `unit_price` |

Le date `shipped_at` e `canceled_at` servono alla consultazione (si mostrano quando si cerca un ordine) e non fanno parte di nessuna chiave: non si può quindi cercare per queste date (vedi sezione 8).

I prodotti sono **annidati** nell'ordine e non in una tabella separata. Si leggono sempre insieme, quindi una sola lettura restituisce l'ordine completo: DynamoDB non ha i `JOIN` dei database relazionali. 

I prezzi si salvano come `Decimal` perché Boto3 rifiuta i `float`.

### 5.5 Stati dell'ordine

Definiti in `config.py` come enumerazione `StatoOrdine`:

| Nome (salvato nel database) | Descrizione |
|---|---|
| `IN_ATTESA_SPEDIZIONE` | Ordine ricevuto, in attesa di essere spedito |
| `IN_SPEDIZIONE` | Ordine consegnato al corriere |
| `EVASO` | Ordine consegnato al cliente |
| `ANNULLATO` | Ordine annullato (cancellazione logica) |

Flusso previsto: `IN_ATTESA_SPEDIZIONE` → `IN_SPEDIZIONE` → `EVASO`. In produzione la consegna (`EVASO`) sarebbe comunicata dal corriere o da un altro sistema: nel progetto la simula `03_crud_orders.py`, solo a scopo dimostrativo. 

Un ordine può essere annullato (`ANNULLATO`).

**Passaggi controllati da `update_order_status`.** La condizione sta nella stessa `update_item`, quindi il controllo e la scrittura sono un'unica operazione atomica:

| Nuovo stato | Ammesso solo se l'ordine è                       | Data salvata |
|---|--------------------------------------------------|---|
| `IN_SPEDIZIONE` | `IN_ATTESA_SPEDIZIONE`              | `shipped_at` |
| `ANNULLATO` | `IN_ATTESA_SPEDIZIONE`  | `canceled_at` |
| `EVASO` | `IN_SPEDIZIONE`  | nessuna |

## 6. Esempi di payload

Gli esempi seguono l'ordine degli access pattern della sezione 4 (AP1 → AP12). Negli intervalli di date, `~` serve a includere tutti gli orari dell'ultimo giorno.

### 6.1 AP1 e AP2 - Dettaglio e stato di avanzamento di un ordine

`get_item` sulla tabella principale (`03_crud_orders.py` per AP1, `04_query_orders.py` per AP2):

```json
{
  "Key": { "PK": "ORDER#f3107a1a-ab19-5900-a47d-0cc6f45fe420", "SK": "METADATA" }
}
```

### 6.2 AP3 - Ordini di un cliente in un intervallo di date

```json
{
  "IndexName": "OrdersByCustomer",
  "KeyConditionExpression": "GSI1PK = :cliente AND GSI1SK BETWEEN :da AND :a",
  "ExpressionAttributeValues": {
    ":cliente": "CUSTOMER#C001",
    ":da": "2026-03-10",
    ":a": "2026-03-12~"
  }
}
```

### 6.3 AP4 - Ordini di un cliente in un certo stato

```json
{
  "IndexName": "OrdersByCustomer",
  "KeyConditionExpression": "GSI1PK = :cliente",
  "FilterExpression": "#st = :stato",
  "ExpressionAttributeNames": { "#st": "status" },
  "ExpressionAttributeValues": { ":cliente": "CUSTOMER#C001", ":stato": "IN_ATTESA_SPEDIZIONE" }
}
```

- Il `FilterExpression` è applicato da DynamoDB **dopo** aver letto gli ordini del cliente (vedi sezione 8).

### 6.4 AP5 - Ordini in un certo stato

```json
{
  "IndexName": "OrdersByStatus",
  "KeyConditionExpression": "GSI2PK = :stato",
  "ExpressionAttributeValues": { ":stato": "IN_ATTESA_SPEDIZIONE" }
}
```

### 6.5 AP6 - Ordini di un cliente

```json
{
  "IndexName": "OrdersByCustomer",
  "KeyConditionExpression": "GSI1PK = :cliente",
  "ExpressionAttributeValues": { ":cliente": "CUSTOMER#C001" }
}
```

### 6.6 AP7 - Creazione di un ordine

Ordine come salvato in tabella con `put_item` (dal dataset `mock_orders.json`). Nel file i prezzi sono stringhe: lo script li converte in `Decimal`, quindi in tabella sono attributi numerici:

```json
{
  "PK": "ORDER#f3107a1a-ab19-5900-a47d-0cc6f45fe420",
  "SK": "METADATA",
  "GSI1PK": "CUSTOMER#C001",
  "GSI1SK": "2026-03-10T09:15:00Z#f3107a1a-ab19-5900-a47d-0cc6f45fe420",
  "GSI2PK": "IN_ATTESA_SPEDIZIONE",
  "GSI2SK": "2026-03-10T09:15:00Z#f3107a1a-ab19-5900-a47d-0cc6f45fe420",
  "customer_id": "C001",
  "order_id": "f3107a1a-ab19-5900-a47d-0cc6f45fe420",
  "created_at": "2026-03-10T09:15:00Z",
  "status": "IN_ATTESA_SPEDIZIONE",
  "products": [
    { "product_code": "PASTA-500", "name": "Spaghetti 500g", "quantity": 3, "unit_price": 1.20 },
    { "product_code": "LATTE-1L", "name": "Latte intero 1L", "quantity": 2, "unit_price": 1.55 }
  ]
}
```

- La scrittura usa `ConditionExpression: "attribute_not_exists(PK) AND attribute_not_exists(SK)"`, così `put_item` non sovrascrive un ordine con la stessa chiave.

### 6.7 AP8 - Cambio di stato di un ordine

```json
{
  "Key": { "PK": "ORDER#f3107a1a-ab19-5900-a47d-0cc6f45fe420", "SK": "METADATA" },
  "UpdateExpression": "SET #st = :status, GSI2PK = :status, shipped_at = :changed_at",
  "ConditionExpression": "attribute_exists(PK) AND #st = :st_ok_to_ship",
  "ExpressionAttributeNames": { "#st": "status" },
  "ExpressionAttributeValues": { ":status": "IN_SPEDIZIONE", ":changed_at": "2026-03-11T12:05:00Z", ":st_ok_to_ship": "IN_ATTESA_SPEDIZIONE" }
}
```

- `status` è una **parola riservata** di DynamoDB, quindi nell'espressione si usa l'alias `#st`.
- La condizione `attribute_exists(PK)` evita che `update_item` **crei** un ordine nuovo se la chiave non esiste.
- La condizione `#st = :st_ok_to_ship` permette di spedire solo un ordine in attesa di spedizione. Se lo stato è diverso, DynamoDB non scrive nulla e restituisce `ConditionalCheckFailedException`: lo script legge l'ordine e mostra il motivo (ordine inesistente oppure stato non valido).
- `GSI2PK` e `status` vengono aggiornati nella stessa operazione; la GSI riflette la modifica con **consistenza eventuale**.
- `shipped_at` si aggiunge solo quando l'ordine passa in `IN_SPEDIZIONE`. Per l'annullamento si usa allo stesso modo `canceled_at` (vedi 6.8). Per l'evasione (`EVASO`) la condizione richiede lo stato `IN_SPEDIZIONE` (`:st_ok_to_deliver`) e non si salva nessuna data.

### 6.8 AP9 - Annullamento o eliminazione di un ordine

Annullamento (cancellazione logica), un `update_item` come in 6.7 ma con `canceled_at` e la condizione sullo stato di partenza:

```json
{
  "Key": { "PK": "ORDER#f3107a1a-ab19-5900-a47d-0cc6f45fe420", "SK": "METADATA" },
  "UpdateExpression": "SET #st = :status, GSI2PK = :status, canceled_at = :changed_at",
  "ConditionExpression": "attribute_exists(PK) AND #st = :st_ok_to_cancel",
  "ExpressionAttributeNames": { "#st": "status" },
  "ExpressionAttributeValues": { ":status": "ANNULLATO", ":changed_at": "2026-03-11T12:05:00Z", ":st_ok_to_cancel": "IN_ATTESA_SPEDIZIONE" }
}
```

Eliminazione fisica (`delete_item`, solo dimostrativa):

```json
{
  "Key": { "PK": "ORDER#f3107a1a-ab19-5900-a47d-0cc6f45fe420", "SK": "METADATA" },
  "ConditionExpression": "attribute_exists(PK)"
}
```

### 6.9 AP10 - Ordini in un certo stato in un intervallo di date

```json
{
  "IndexName": "OrdersByStatus",
  "KeyConditionExpression": "GSI2PK = :stato AND GSI2SK BETWEEN :da AND :a",
  "ExpressionAttributeValues": { ":stato": "IN_ATTESA_SPEDIZIONE", ":da": "2026-03-10", ":a": "2026-03-12~" }
}
```

### 6.10 AP11 - Report per periodo

Una `query` per ciascuno degli stati di `StatoOrdine` (qui `EVASO`):

```json
{
  "IndexName": "OrdersByStatus",
  "KeyConditionExpression": "GSI2PK = :stato AND GSI2SK BETWEEN :da AND :a",
  "ExpressionAttributeValues": { ":stato": "EVASO", ":da": "2026-03-10", ":a": "2026-03-12~" }
}
```

- Per il report di un solo giorno (oggi) data iniziale e finale coincidono.
- Il totale di ogni ordine (quantità × prezzo unitario di ogni prodotto) e le somme per stato si calcolano in Python con `Decimal`.

### 6.11 AP12 - Tutti gli ordini (solo dimostrativo)

Lo script esegue una `scan` senza condizioni. Per leggere le pagine successive, passa `ExclusiveStartKey` con il valore di `LastEvaluatedKey` restituito dalla chiamata precedente.

## 7. Scelte progettuali

| Decisione | Alternativa | Motivazione per FastDrop                                                                                                                                                                       |
|---|---|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **On-demand** | Provisioned (capacità fissa) | Il traffico è soggetto a picchi (promozioni, festività) e deve adattarsi alle variazioni di traffico; con on-demand si paga l'uso reale.                                                       |
| **PK = ordine (`ORDER#<uuid>`)** | PK = cliente | L'`order_id` è un identificativo univoco su tutta la base dati. Con PK = ordine lo garantisce il database. Con PK = cliente non sarebbe possibile né imporlo né cercare un ordine dal solo ID. |
| **SK fissa `METADATA`** | SK = data dell'ordine | Convenzione nel modello a tabella unica. L'ordinamento per data serve alle ricerche per cliente e per stato, quindi sta nella Sort Key dei due indici.                                         |
| **UUID generato dall'applicazione** | ID progressivo o scelto dall'utente | Gli UUID sono casuali e con bassa collisione, permettono quindi una distribuzione uniforme.                                                                                                         |
| **GSI per cliente** | `scan` con filtro | Il cliente vede i propri ordini in ordine cronologico, senza leggere l'intera tabella.                                                                                                         |
| **GSI per stato** | `scan` con filtro | Il magazziniere vede subito gli ordini da lavorare (**efficienza operativa**).                                                                                                                 |
| **Prodotti annidati** | Tabella separata | Una sola lettura restituisce l'ordine completo (**bassa latenza**).                                                                                                                            |
| **Condizioni nelle scritture** | Scrivere senza controlli | Evitano sovrascritture e aggiornamenti di ordini inesistenti.                                                                                                                                  |
| **Cancellazione logica (`ANNULLATO`)** | `delete_item` | L'ordine resta consultabile (**tracciabilità**). La cancellazione fisica esiste comunque.                                                                                                      |
| **Prezzi come `Decimal`** | `float` | Evita errori di arrotondamento. Boto3 non accetta i `float`.                                                                                                                                   |

## 8. Limiti

- **Nessun join né aggregazioni:** DynamoDB non ha `JOIN` né `GROUP BY`. Totali e conteggi vanno calcolati dall'applicazione.
- **Unicità dell'ID:** il database garantisce che due ordini non abbiano la stessa chiave, ma l'UUID è generato dall'applicazione. L'unicità vale finché gli ordini si creano con `create_order`.
- **Consistenza eventuale sui GSI:** le ricerche per cliente e per stato passano dagli indici, che possono restare indietro di qualche istante rispetto alla tabella. Un ordine appena creato potrebbe non comparire subito negli elenchi. La lettura per ID (`get_item`) può invece richiedere la consistenza forte (`ConsistentRead`).
- **Costo di scrittura:** ogni ordine viene scritto tre volte (tabella e due indici) e ogni cambio di stato aggiorna l'indice per stato.
- **Query per cliente + stato:** usa un filtro che DynamoDB applica **dopo** aver letto gli ordini del cliente. Con pochi ordini per cliente il costo è trascurabile.
- **Ricerca per data limitata:** non si possono cercare tutti gli ordini di una data senza indicare lo stato o il cliente. Il report per periodo aggira il limite interrogando uno stato alla volta, quindi con una query per stato.
- **Date di spedizione e annullamento solo informative:** le ricerche per data e il report per periodo usano la data di **creazione** dell'ordine: il report conta gli ordini creati nel periodo, raggruppati per stato attuale (`GSI1SK` e `GSI2SK`). Non si può quindi contare "gli ordini spediti oggi": sarebbe possibile usando la data dell'ultimo cambio di stato nella chiave dell'indice.
- **Stato duplicato:** `status` e `GSI2PK` contengono la stessa informazione e vanno aggiornati insieme.
- **Concentrazione sullo stesso stato:** con `GSI2PK` uguale per tutti gli ordini di uno stato, in produzione con volumi molto alti molti ordini finirebbero sulla stessa partizione dell'indice.
- **`scan` solo dimostrativo:** le query operative e il report usano chiavi e indici, mentre `get_all_orders()` (`03_crud_orders.py`) legge tutti gli ordini con `scan`. Lo `scan` percorre l'intera tabella, quindi tempo e costo crescono con il numero di ordini: va bene per la dimostrazione con pochi dati, ma non è indicato per tabelle grandi.
- **Paginazione:** una `query` o uno `scan` restituiscono al massimo 1 MB di dati. Le funzioni di ricerca di `04_query_orders.py`, il report di `05_report.py` e `get_all_orders()` gestiscono la pagina successiva con `LastEvaluatedKey`.

## 9. Script Python (Boto3)

```
gestione_ordini_Fastdrop_progetto/
├── config.py               # costanti (endpoint, regione, tabella, indici, SK) ed enum StatoOrdine
├── connection.py           # connessione a DynamoDB Local, accesso alla tabella, verifica iniziale e messaggi d'errore leggibili
├── files/mock_orders.json  # dataset di prova (16 ordini)
├── 00_delete_prev_table.py # OPZIONALE: elimina la tabella Orders se esiste (da usare solo se necessario ricreare la tabella)
├── 01_create_table.py      # creazione tabella e indici OrdersByCustomer e OrdersByStatus
├── 02_insert_mock_orders.py  # caricamento degli ordini di prova
├── 03_crud_orders.py      # create, read (singolo e tutti), update (spedizione ed evasione), annullamento e delete di un ordine (menu da terminale)
├── 04_query_orders.py     # query operative (cliente, date, stato), a scelta da menu
└── 05_report.py           # report per periodo (oggi o intervallo): ordini e totale per stato
```

**Nota sull’ambiente:** il progetto usa DynamoDB Local per verificare lo schema e le operazioni CRUD, le query e il report. L’ambiente locale non dimostra le garanzie di disponibilità, scalabilità, prestazioni o i costi del servizio DynamoDB su AWS. I riferimenti a queste caratteristiche descrivono gli obiettivi dell’architettura prevista in produzione.

**Attenzione:** `00_delete_prev_table.py` elimina la tabella Orders e tutti i dati al suo interno. Da eseguire solo per ricreare la tabella. I dati presenti verranno persi.

**Esecuzione** (con DynamoDB Local avviato in Docker sulla porta 8000, come descritto in `01_create_table.py`), nell'ordine:

```bash
# Opzionale: elimina la tabella Orders e tutti i suoi dati, per ricrearla da zero
# python 00_delete_prev_table.py
python 01_create_table.py
python 02_insert_mock_orders.py
python 03_crud_orders.py
python 04_query_orders.py
python 05_report.py
```

> Se la tabella `Orders` esiste già con uno schema precedente, `01_create_table.py` non la ricrea: va prima eliminata con lo script `00_delete_prev_table.py` (vedi le istruzioni nel file).

**Scenari simulati**

1. Ricerca degli ordini di un cliente.
2. Ordini di un cliente in un intervallo di date.
3. Ordini da spedire di un cliente.
4. Elenco di tutti gli ordini in attesa di spedizione (con paginazione).
5. Stato di avanzamento di un ordine dato il suo ID.
6. Ordini da spedire in un intervallo di date su tutti i clienti.
7. Report degli ordini creati in un periodo (oggi o intervallo scelto): numero di ordini e totale in euro per ogni stato.
8. Operazioni su un singolo ordine, a scelta da menu: creazione, lettura, spedizione, evasione (solo dimostrativa), annullamento, eliminazione.
9. Elenco di tutti gli ordini presenti, con `scan` (solo dimostrativo, vedi sezione 8).

## 10. Costi

Con la modalità on-demand non si paga capacità riservata: i costi dipendono da scritture, letture e dati archiviati. Ogni scrittura costa di più perché viene copiata anche nei due indici `OrdersByCustomer` e `OrdersByStatus`.

**Nota sull'ambiente:** le considerazioni sui costi sono progettuali e il progetto locale non misura i costi effettivi su AWS.

## 11. Conclusioni

Le query operative e il report usano la chiave primaria o gli indici; `scan` è usato soltanto per la lettura dimostrativa di tutti gli ordini. Le scelte sono motivate dalle esigenze di FastDrop.


