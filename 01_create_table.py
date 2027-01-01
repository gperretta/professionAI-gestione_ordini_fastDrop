"""
01 - CREAZIONE TABELLA PRINCIPALE

PRE-REQUISITI

- Avere docker installato con l'immagine 'amazon/dynamodb-local' (pull da docker hub).
- Avere installato BotoCore e Boto3 con 'pip install boto3 botocore'

ISTRUZIONI

1. Avvia localmente docker
2. Lanciare nel terminale il comando
'docker run -d --name dynamodb-local -p 8000:8000 amazon/dynamodb-local:latest -jar DynamoDBLocal.jar -sharedDb'
3. Verificare sia stato avviato correttamente con il comando 'docker ps' oppure da docker desktop (es. log o containers)
    A questo punto, sarà possibile comunicare localmente con DynamoDB usando la porta 8000.
4. Per avviare lo script lanciare nel terminale il comando
'python 01_create_table.py'

TABELLA ORDINI

Chiave primaria composta:
- PK: identifica l'ordine, nel formato ORDER#<order_id> (l'order_id è un UUID)
- SK: valore fisso METADATA (un solo item per ordine)

Indice secondario globale OrdersByCustomer:
- GSI1PK: identifica il cliente, nel formato CUSTOMER#<customer_id>
- GSI1SK: ordina gli ordini del cliente per data di creazione e ID,
          nel formato <created_at>#<order_id>

Indice secondario globale OrdersByStatus:
- GSI2PK: stato dell'ordine, per esempio IN_ATTESA_SPEDIZIONE
- GSI2SK: ordina gli ordini per data di creazione e ID,
          nel formato <created_at>#<order_id>

Accessi supportati:
- PK + SK: recuperare un singolo ordine tramite il suo ID
- GSI1PK + GSI1SK: recuperare e ordinare gli ordini di un cliente
- GSI2PK + GSI2SK: recuperare e ordinare gli ordini per stato

NOTA: se esiste già una tabella 'Orders' creata con uno schema precedente, questo script non la ricrea.
Se la tabella Orders esiste già con uno schema precedente, eliminarla prima di eseguire nuovamente questo script.
Per l'eliminazione della tabella, eseguire lo script dedicato: 00_delete_prev_table.py.
"""
from config import TABLE_NAME, CUSTOMER_INDEX, STATUS_INDEX
from connection import create_connection, describe_error
from botocore.exceptions import BotoCoreError, ClientError

try:
    print(f"\nConnessione...")
    # Connessione a dynamodb
    dynamodb = create_connection()

    print(f"\n\nCreazione tabella {TABLE_NAME}")
    # Verifico che la tabella non esista già
    if TABLE_NAME in [existing_table.name for existing_table in dynamodb.tables.all()]:
        table = dynamodb.Table(TABLE_NAME)
        print(f"Tabella {TABLE_NAME} esistente!")
    else:
        # Altrimenti la creo
        table = dynamodb.create_table(
            TableName=TABLE_NAME,
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
                {"AttributeName": "GSI1PK", "AttributeType": "S"},
                {"AttributeName": "GSI1SK", "AttributeType": "S"},
                {"AttributeName": "GSI2PK", "AttributeType": "S"},
                {"AttributeName": "GSI2SK", "AttributeType": "S"},
            ],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": CUSTOMER_INDEX,
                    "KeySchema": [
                        {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                        {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
                {
                    "IndexName": STATUS_INDEX,
                    "KeySchema": [
                        {"AttributeName": "GSI2PK", "KeyType": "HASH"},
                        {"AttributeName": "GSI2SK", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                },
            ],
            BillingMode="PAY_PER_REQUEST",
        )
        print(f"Creazione della tabella {TABLE_NAME} in corso...")

        table.wait_until_exists()
        print(f"Tabella {TABLE_NAME} creata!")
except ClientError as cerror:
    # Se DynamoDB risponde, ma con un errore
    cerror_message = cerror.response.get("Error", {}).get("Message", "errore generico")
    print(f"Impossibile creare la tabella {TABLE_NAME}: {cerror_message}")
except BotoCoreError as berror:
    # Errori di connessione/comunicazione (es. container non avviato)
    print(f"Impossibile creare la tabella {TABLE_NAME}: {describe_error(berror)}")
