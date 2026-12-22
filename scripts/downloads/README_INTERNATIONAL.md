# Descarga de fuentes de Brasil México y Colombia

Los programas descargan fuentes oficiales para evaluar una extensión regional
del estudio chileno. Conservan los archivos originales y documentan qué se pudo
obtener. La adquisición no implica que las fuentes sean comparables ni incorpora
sus datos al análisis o al manuscrito chileno.

## Dónde se guarda cada cosa

- Código: esta carpeta `scripts/downloads/` del proyecto.
- Datos: `/Volumes/Datos/Asesorias_Data/Autism/Internacional/`, en las subcarpetas
  `Brasil`, `Mexico` y `Colombia`.
- Procedencia y estado: manifiestos y documentación dentro de cada país.
- Las bases grandes permanecen fuera del repositorio y de Google Drive.

El volumen externo debe estar montado. Para cambiar el destino, indique
`--output-root`; en el programa general es la carpeta internacional, mientras
que en cada programa individual es la carpeta del país.

## Ejecutar o reanudar

Desde la raíz del proyecto, con Python 3.10 o posterior en macOS o Linux:

```sh
# Ver el catálogo sin descargar las bases
python3 scripts/downloads/download_international_sources.py --list

# Consultar el progreso local, sin interrumpir ni duplicar las descargas
python3 scripts/downloads/download_international_sources.py --status

# Descargar o completar las fuentes públicas de los tres países
python3 scripts/downloads/download_international_sources.py

# Ejecutar solamente México
python3 scripts/downloads/download_international_sources.py --countries mexico

# Opciones particulares de cada país
python3 scripts/downloads/download_brazil_sources.py --help
python3 scripts/downloads/download_mexico_sources.py --help
python3 scripts/downloads/download_colombia_sources.py --help
```

Si falla el servicio que prepara los ZIP de DATASUS, se pueden completar los
archivos de salud faltantes mediante su FTP oficial. El programa comprueba los
archivos previos y conserva sus originales:

```sh
python3 scripts/downloads/download_brazil_sources.py --datasets sih_rd sia_ps --transport ftp --workers 8 --manifest-name health_download_manifest.csv
```

Los scripts utilizan la biblioteca estándar de Python. Brasil y México reutilizan
`download_chile_sources.py` y `mexico_range_download.py`; Brasil necesita además
`https_curl_transport.py`. Estos auxiliares deben permanecer en esta misma carpeta.
No es necesario instalar paquetes de Python para la descarga. El acceso HTTPS a
INEP utiliza también `curl`, conservando la verificación del certificado TLS.
Los formatos de origen
(DBC, ZIP, CSV o JSON según la fuente) se conservan sin convertirlos ni unirlos.

## Fuentes y alcance de la adquisición

| País | Fuente | Selección prevista | Qué representa |
|---|---|---|---|
| Brasil | SIH/SUS, RD–AIH Reduzida | 27 unidades federativas, meses de 2019–2024 | Registros de hospitalizaciones financiadas por SUS |
| Brasil | SIA/SUS, PS–Psicossocial | 27 unidades federativas, meses de 2019–2025 | Producción ambulatoria psicosocial; no equivale al stock de seguimiento REM |
| Brasil | INEP, Censo Escolar | Archivos anuales 2019–2025 | Información educativa; revisar el detalle de TEA disponible en cada edición |
| Brasil | INEP, Sinopses Estatísticas da Educação Básica | Archivos anuales 2019–2025 | Cuadros educativos por territorio y tipo de discapacidad; revisar las categorías TGD/TEA y el tipo de clase de cada edición |
| México | SAEH, Secretaría de Salud | Paquete completo de egresos 2008–2024 y paquete de afecciones 2008–2024 | Episodios y afecciones adicionales que deben vincularse por las claves documentadas |
| México | SAEH sectorial | Paquete completo 2004–2024 | Cobertura institucional distinta; el diccionario consultado documenta diagnóstico principal |
| Colombia | RIPS agregado, datos.gov.co | F80–F89 y denominadores agregados, años disponibles desde 2019 | Atenciones agregadas por diagnóstico y territorio, no registros individuales |

México publica los archivos como series completas; por eso se conservan también
los años anteriores a 2019. El recorte al periodo común corresponde al análisis
posterior. La publicación abierta colombiana identificada termina en 2021:
la ausencia de 2022–2025 en ella es una limitación de disponibilidad, no un cero.
Los cubos SISPRO y los microdatos que requieren credenciales no se descargan
mediante estos programas.

En los encabezados de los CSV públicos del Censo Escolar brasileño 2019–2025
descargados no se identificaron variables explícitas de autismo/TEA/TGD. Las
ediciones 2019–2024 contienen principalmente información escolar agregada y la
edición 2025 cambia a seis tablas públicas. Estos archivos, por sí solos, no
acreditan la posibilidad de reproducir la serie educativa de autismo de Chile.
Por ello se incluyen también las Sinopses oficiales. La hoja 1.43 de 2019 tiene
una columna propia de «Autismo», además de identificar la unidad federativa y el
municipio; cuenta matrículas en clases comunes. El título general menciona TGD,
pero la columna de autismo no agrupa automáticamente todos los TGD. En 2025, la
hoja 1.65 contiene la columna «Transtorno do Espectro Autista», también para
clases comunes y con la misma desagregación geográfica. Se verificaron los
encabezados de 2019 y 2025: son matrículas, no personas únicas ni diagnósticos
clínicos. Cambian la numeración de tablas y la presentación de clases comunes
y exclusivas; se deben revisar las definiciones entre años antes de comparar
tasas o países.

Fuentes oficiales:

- [DATASUS, transferencia de archivos](https://datasus.saude.gov.br/transferencia-de-arquivos/).
- [Ministerio de Salud de Brasil, acceso a SIH y SIA](https://www.gov.br/saude/pt-br/acesso-a-informacao/sic/dados-em-transparencia-ativa/saes).
- [INEP, microdatos del Censo Escolar](https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/censo-escolar).
- [INEP, Sinopses Estatísticas da Educação Básica](https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/sinopses-estatisticas/educacao-basica).
- [INSP, SAEH de la Secretaría de Salud](https://riisp.insp.mx/nada/index.php/catalog/18).
- [INSP, diccionario de afecciones](https://riisp.insp.mx/nada/index.php/catalog/18/data-dictionary/F2?file_name=Afecciones).
- [INSP, SAEH sectorial](https://riisp.insp.mx/nada/index.php/catalog/19).
- [Colombia, RIPS agregado publicado por MinSalud](https://www.datos.gov.co/d/4k9h-8qiu).
- [SISPRO, consulta de atenciones en salud](https://www.sispro.gov.co/central-gestion-del-conocimiento/Pages/Construya-su-consulta-afiliaciones-en-salud.aspx).

## Comprobaciones y límites

Los manifiestos conservan las URLs, fechas, tamaños y SHA-256 locales. Los ZIP
se verifican como contenedores y se comprueba su integridad. Un SHA-256 local
identifica el archivo recibido; no es una certificación de validez científica.
Los paquetes temporales que genera DATASUS no proporcionan una identidad estable
para reanudar por rangos: cada paquete se descarga completo y se verifica su CRC
antes de extraer los DBC esperados. Los paquetes ya completos se reutilizan.
México e INEP utilizan
ETag fuerte para comprobar la identidad de cada archivo durante la reanudación.
Los archivos parciales no se presentan como descargas completas. Los errores de
acceso o los periodos que el proveedor no publique deben permanecer visibles.

Antes de una comparación con Chile, hay que revisar la disponibilidad de F84 en
diagnóstico principal y secundario, número y completitud de posiciones,
instituciones incluidas, definición del episodio, periodos de reporte y
denominadores. Los identificadores administrativos no deben suponerse
identificadores estables de personas. La validación de readmisiones, personas
únicas, prevalencia o enlaces entre sectores queda fuera de esta adquisición.

Los originales se conservan sin filtrar F84. La excepción es la descarga
colombiana: solicita extractos agregados del bloque F80–F89 y sus denominadores,
dejando registradas las consultas utilizadas. Los códigos seleccionados para el
análisis de autismo, incluida la exclusión de F84.2, se aplicarán posteriormente.
