# SES-GO — Análise exploratória de comentários públicos do Instagram

Protótipo acadêmico local. Não é um coletor automatizado do Instagram. Não fornece acesso a dados protegidos ou contorna controles da Meta.

## Requisitos
Linux Mint/Ubuntu, Docker Engine e plugin Docker Compose, 16 GB RAM recomendados.

## Execução
```bash
docker compose up -d --build
```
Abra http://localhost:8501 para importar `data/exemplo.csv`, classificar e consultar o dashboard.
HDFS NameNode UI: http://localhost:9870.

## Spark e HDFS
Depois de importar comentários, execute:
```bash
docker compose --profile processing run --rm spark
```
O job exporta comentários normalizados em Parquet para `/sesgo/processed/comments` no HDFS. Pode ser necessário aguardar os serviços HDFS ficarem prontos.

## Hive (opcional, experimental)
Execute primeiro o processamento Spark para criar os arquivos Parquet. Em seguida:
```bash
docker compose --profile hive up -d hive
docker compose --profile hive exec hive beeline -u 'jdbc:hive2://localhost:10000/default' -n hive -f /dev/stdin < sql/hive.sql
```
O serviço Hive 4 usa metastore Derby embutido neste laboratório: **não é adequado para produção**, pode demorar a iniciar e não foi validado com Docker neste ambiente. Se o Hive falhar, o painel continua funcional via PostgreSQL. O Hive é opcional para reduzir consumo de RAM.

## Dados e ética
- Somente importe arquivos coletados com autorização e por meios permitidos.
- Remova nomes, identificadores de perfis e dados sensíveis, especialmente dados de pacientes.
- Comentários de Instagram são uma amostra enviesada, não uma medida representativa da satisfação da população.
- O painel permite selecionar IA multilíngue local (modelo CardiffNLP XLM-RoBERTa, baixado no primeiro uso) ou regras demonstrativas. Ambos podem errar ironia, negação e contexto; valide manualmente antes de decisões.
- Não exponha o Streamlit ou PostgreSQL à internet. Altere a senha do banco antes de uso fora de laboratório.

## Estrutura
`app/` Streamlit e importação; `processor/` Spark local; `config/` Hadoop; `sql/` PostgreSQL e exemplo de Hive; `data/` dados fictícios.

## Limitações conhecidas
A importação grava no PostgreSQL; o job Spark opcional exporta Parquet ao HDFS. O pipeline ainda não implementa orquestração contínua, ajuste fino específico para saúde pública ou validação operacional do Hive. Os dados demonstrativos são fictícios.

## IA e recursos
O modelo de sentimento é pré-treinado, **não treinado especificamente para comentários da SES-GO**. A classificação de assuntos continua baseada em regras. A instalação de PyTorch aumenta o tempo de build e o uso de disco/RAM. Recomenda-se testar 50–100 comentários rotulados manualmente e medir acurácia e F1 por classe.

## Segurança e limitações
O Hive 4 foi incluído como perfil experimental; o Docker não está disponível no ambiente em que este ZIP foi montado. O modelo é baixado do Hugging Face na primeira execução; isso não envia comentários à API, mas requer internet para baixar pesos. Não inclua dados pessoais sensíveis nos arquivos importados.

## Correção do tokenizador (v3)
A IA XLM-RoBERTa usa SentencePiece. A v3 instala `sentencepiece` e `protobuf` e força `AutoTokenizer.from_pretrained(..., use_fast=False)`, evitando a conversão automática Tiktoken. Reconstrua a imagem do serviço após atualizar: `docker compose build --no-cache app` e `docker compose up -d app`. O primeiro carregamento exige internet para baixar o modelo.
