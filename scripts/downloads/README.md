# Descarga reproducible de datos chilenos

Estos programas adquieren las fuentes oficiales que pueden fortalecer el estudio de autismo sin copiar las bases grandes dentro del repositorio. El código y el catálogo quedan en Git; los archivos descargados se guardan en el disco externo.

## Uso rápido

Con `/Volumes/Datos` montado:

```sh
# Comprobar las bases canónicas ya disponibles, sin usar internet
python scripts/download_hospital_data.py --audit
python scripts/download_new_chile_data.py --audit

# Ver el catálogo hospitalario sin descargar
python scripts/download_hospital_data.py --list

# Completar metadatos y fuentes hospitalarias pequeñas; reutiliza GRD/REM/DEIS existentes
python scripts/download_hospital_data.py

# Descargar denominadores, encuestas, educación y contexto territorial
python scripts/download_new_chile_data.py

# Resolver URLs y tamaños sin escribir
python scripts/download_new_chile_data.py --dry-run

# Fuentes ambientales de suelo y agua: listar, probar sin escribir y descargar
python scripts/download_environment_data.py --list
python scripts/download_environment_data.py --dry-run
python scripts/download_environment_data.py
```

Para disponer de P2/P6 de manera reproducible, primero hay que conservar los
ZIP REM oficiales —la carpeta `SerieA/sources/official_zips` conserva ese nombre
por compatibilidad histórica, pero cada ZIP contiene **todas** las series— y
después extraer Serie P:

```sh
python scripts/download_hospital_data.py \
  --dataset deis_rem --retain-sources --include-large --years 2019 2025

python scripts/downloads/extract_rem_series_p.py --years 2019-2025
```

El extractor valida rutas internas, esquema, año, firma y CRC, escribe de forma
atómica y genera `/Volumes/Datos/Asesorias_Data/REM/SerieP/manifest_extract_rem_series_p.csv`
con tamaño y SHA-256. Una segunda ejecución verifica y conserva los archivos
idénticos.

La ruta compartida se toma de `ASESORIAS_DATA_ROOT` y por defecto es `/Volumes/Datos/Asesorias_Data`. Las nuevas fuentes específicas del proyecto van a `AUTISM_DATA_ROOT` o, si no está definida, a `${ASESORIAS_DATA_ROOT}/Autism`.

El punto de entrada completo es:

```sh
python scripts/downloads/download_chile_sources.py --profile core
python scripts/downloads/download_chile_sources.py --dataset encavi_2023_2024 endide_2022
python scripts/downloads/download_chile_sources.py --profile all --years 2019 2024
```

## Qué cubre

| Grupo | Fuentes automáticas | Función prevista |
|---|---|---|
| Hospital | GRD público 2019–2024, egresos DEIS, REM, REM-20, establecimientos, diccionarios GRD | Núcleo, profundidad/cobertura de codificación y panel estable |
| Cobertura | Beneficiarios FONASA, inscritos APS, beneficiarios ISAPRE | Denominadores y sesgo público/privado |
| Población | Proyecciones INE y Censo 2024 | Denominadores y sensibilidad |
| Encuestas | ENDIDE 2022 y ENCAVI 2023–2024 | Benchmarks poblacionales externos |
| Educación | Informes PIE/SINACES y EVE-JUNAEB 2019–2025 | Triangulación escolar y definiciones |
| Territorio | Pobreza comunal SAE 2024 | Covariable territorial preespecificada |
| Ambiente | Emisiones al agua, riles al alcantarillado, residuos peligrosos y lodos del RETC; censos agropecuarios 2007 y 2021; origen del agua en los censos 2017 y 2024; estaciones de calidad de aguas de la DGA | Exposición ambiental comunal, como contraste de una explicación alternativa del conglomerado territorial |

El ZIP REM anual contiene todas las series necesarias. Por eso A03, A05, A27,
A28, P2 y P6 no se descargan como seis copias separadas. Los códigos, unidades y
quiebres comprobados están en [rem_pathway_codes.csv](rem_pathway_codes.csv), y
la revisión empírica completa está en [DATA_REVIEW.md](DATA_REVIEW.md).

Los enlaces GRD proceden de la pestaña **Catálogo de Datos** del [tablero público de FONASA](https://public.tableau.com/views/PropuestaTableroGRD/PropuestaTableroGRD?:showVizHome=no). Los archivos observados cubren 65 hospitales en 2019–2022, 68 en 2023 y 72 en 2024; incluyen hospitalización y cirugía mayor ambulatoria. Debe informarse la cobertura anual y usarse el panel fijo de 65 como sensibilidad. FONASA exige citar `datosabiertos.fonasa.cl`. Los archivos originales se pueden retener así:

```sh
python scripts/download_hospital_data.py \
  --dataset grd_publico \
  --retain-sources \
  --include-large \
  --full-archive-check
```

Sin `--retain-sources`, el programa detecta `GRD/GRD_PUBLICO_<año>.csv`, `REM/SerieA/SerieA_<año>.csv` y `DEIS/Egresos/<año>.csv` y no crea copias redundantes. La adquisición de fuentes nunca reemplaza esos canónicos.

## Fuentes ambientales de suelo y agua

El perfil `environment` reúne las fuentes abiertas de cobertura nacional que permiten contrastar una exposición ambiental como explicación alternativa del conglomerado territorial. No forma parte de `context` ni de `core`: se corre con su propio punto de entrada o con `--profile environment`, y `--profile all` lo incluye.

```sh
python scripts/download_environment_data.py --dry-run   # consulta los 160 archivos sin escribir
python scripts/download_environment_data.py             # descarga; se puede interrumpir y repetir
python scripts/download_environment_data.py --audit     # comprueba lo descargado, sin usar internet
python scripts/download_environment_data.py --dataset retc_water_emissions --years 2005 2018
```

Todo queda en el almacén del proyecto: `${AUTISM_DATA_ROOT}/Ambiente/` y, para los censos de población, `${AUTISM_DATA_ROOT}/Poblacion/INE/`.

| Fuente | Archivos | Tamaño fijado | Carpeta |
|---|---|---|---|
| RETC: emisiones a cuerpos de agua, 2005-2024 | 20 | no | `Ambiente/RETC/Emisiones_agua` |
| RETC: riles al alcantarillado, 2005-2020 | 16 | no | `Ambiente/RETC/Riles_alcantarillado` |
| RETC: residuos peligrosos, generación y destinatarios, 2006-2025 | 40 | no | `Ambiente/RETC/Residuos_peligrosos` |
| RETC: lodos de plantas de aguas servidas, 2014-2025 | 12 | no | `Ambiente/RETC/Lodos_PTAS` |
| RETC: establecimientos (fotografía de 2018) | 1 | 3,0 MB | `Ambiente/RETC/Establecimientos` |
| Censo agropecuario 2021: tabulados | 21 | 11,5 MB | `Ambiente/INE/Censo_Agropecuario_2021/tabulados` |
| Censo agropecuario 2021: microdatos de las secciones 8, 9, 10 y 11 | 18 | 331,7 MB | `Ambiente/INE/Censo_Agropecuario_2021/microdatos` |
| Censo agropecuario 2021: diccionario, cédula y metodología | 6 | 6,2 MB | `Ambiente/INE/Censo_Agropecuario_2021/documentos` |
| Censo agropecuario 2007: tabulados e informe metodológico | 18 | 6,8 MB | `Ambiente/INE/Censo_Agropecuario_2007` |
| Censo 2017: origen del agua, tabulado 7.3 y microdatos | 6 | 40,9 MB | `Poblacion/INE/Censo_2017` |
| Censo 2024: servicios básicos de la vivienda | 1 | no | `Poblacion/INE/Censo_2024` |
| DGA: capa de estaciones de calidad de aguas | 1 | 85 kB | `Ambiente/DGA/Calidad_aguas` |

Los tamaños fijados suman 400 MB y son los que informa cada fuente; si la fuente reemplaza un archivo por otro de distinto tamaño, ese archivo no se descarga y el programa lo avisa. Los archivos anuales del RETC no llevan tamaño en el catálogo: `--dry-run` los informa. Como referencia, los de 2019 pesan entre 0,4 MB (lodos) y 17 MB (generación de residuos peligrosos).

Antes de usarlas conviene tener presente lo siguiente:

- Las cifras del RETC son toneladas declaradas por los establecimientos, sin verificación independiente. La codificación y las columnas cambian entre conjuntos y entre años: hay CSV en Latin-1 y en UTF-8 con BOM, y la comuna viene con código en unos y solo por nombre en otros. Hay que revisar los encabezados antes de unir años.
- La serie de riles al alcantarillado termina en 2020. El portal lista 2021 a 2024 sin archivo, porque el RETC no recibió esos datos de su fuente de origen.
- Para sumar un año nuevo del RETC se copia el enlace de descarga que muestra el recurso en la página del conjunto, se agrega a `resources` con su `year` y su `filename`, y se sube en uno el `min_count` de su fila en `audit_checks`.
- Ningún tabulado del censo agropecuario 2021 publica el uso de agroquímicos. Las preguntas sobre fertilizantes, plaguicidas y herbicidas están en la sección 11 de los microdatos, por establecimiento y solo con región. Para llevarlas a comuna hay que unirlas por `GUID` y `Establecimiento` con los predios de la sección 8, que traen `CUT_COMUNA` y la superficie por uso del suelo.
- Los tabulados comunales revisados del censo agropecuario 2021 (uso del suelo, frutales por especie y categoría de cultivo) identifican la comuna por nombre, sin código CUT. Los de 2007 usan la división comunal de ese año.
- Los microdatos del Censo 2017 vienen en RAR; para abrirlos se necesita `unar`, 7-Zip o `bsdtar`.
- La capa de la DGA trae la ubicación de las estaciones, no las mediciones.
- Cualquier cruce con estas fuentes es ecológico: compara comunas, no personas, y exige fijar de antemano las exposiciones que se van a mirar.

## Descargas grandes

Estas colecciones se describen en el catálogo, pero exigen `--include-large`:

- contenedores oficiales GRD, REM y egresos cuando no existe ya el canónico;
- microdatos individuales FONASA 2018–2025 (aproximadamente 1,82 GB comprimidos en total);
- microdatos EVE-JUNAEB 2019–2025 (aproximadamente 9,6 GB según el catálogo al 4 de septiembre de 2026);
- CASEN 2024 (aproximadamente 1,6 GB).

La opción evita descargar varios gigabytes por accidente. Los agregados FONASA suelen bastar para los denominadores y deben preferirse si responden la pregunta.

Para completar o reanudar las colecciones grandes de contexto:

```sh
python scripts/download_new_chile_data.py \
  --dataset junaeb_eve_microdata casen_2024 casen_2024_metadata fonasa_microdata \
  --include-large --full-archive-check
```

El programa conserva y verifica los archivos completos. CASEN incluye la base
Stata principal, el complemento provincia/comuna, ambos libros de códigos,
cuestionario, nota de uso y documentación metodológica. La alternativa RData
equivalente queda documentada en el catálogo para quien prefiera ese formato.

## Integridad y procedencia

Cada archivo pasa por estas comprobaciones antes de reemplazar el destino:

1. descarga reanudable a un archivo `.part`, con sidecar de identidad remota y
   `If-Range` solo cuando existe un ETag fuerte;
2. rechazo de HTML/XML servido con nombre de datos;
3. comprobación de firma según formato;
4. lectura del directorio ZIP/XLSX y, con `--full-archive-check`, CRC de todos sus miembros;
5. tamaño remoto y `Content-Range` exacto cuando el servidor lo informa;
6. checksum remoto cuando existe, más SHA-256 local;
7. URL GCS fijada a su generación cuando está disponible;
8. reemplazo atómico y bloqueo de corrida para proteger manifiestos y parciales.

La bitácora queda en `${AUTISM_DATA_ROOT}/metadata/download_manifest.csv`, con URL original y resuelta, fecha UTC, tamaño, SHA-256, ETag, modificación remota y ruta relativa. El archivo [source_registry.csv](source_registry.csv) registra además finalidad, cobertura, acceso y limitaciones. Las rutas descargadas no se versionan.

## Fuentes no automáticas

- Los microdatos diagnósticos PIE no tienen una descarga pública reproducible identificada; requieren Transparencia o convenio.
- El Registro Nacional de la Discapacidad no es un denominador de autismo y su acceso masivo es restringido.
- El Registro Nacional de Prestadores Individuales no debe consultarse masivamente sin API o convenio.
- SINIM y los geodatos INE exigen escoger indicador/capa y versión; el catálogo conserva sus páginas de acceso, pero no adivina esa decisión metodológica.
- Las mediciones de calidad de aguas de la DGA se consultan en los reportes del Banco Nacional de Aguas, con un máximo de 10 estaciones por consulta; no hay descarga masiva.
- La serie comunal de origen del agua de la BCN (censos 1992, 2002, 2017 y 2024) es una exportación interactiva.
- Los datos abiertos de SNIFA (autocontrol de riles y unidades fiscalizables) están en carpetas de Google Drive, sin una URL de archivo estable que automatizar.
- El catastro nacional de suelos con potencial presencia de contaminantes del Ministerio del Medio Ambiente no tiene una descarga pública identificada; hay que pedirlo por Transparencia.

Un archivo público no es automáticamente comparable. Antes de unir fuentes hay
que documentar unidad de observación, código CUT, período, residencia frente a
ubicación del establecimiento, cobertura, ponderadores y quiebres de definición.
El catastro DEIS descargable es vigente y mutable, no una secuencia de catastros
anuales; el panel histórico debe reconstruirse desde el reporte observado en
REM/GRD. REM-20 mide establecimiento × área funcional × mes y sirve para
actividad/capacidad, no como población cubierta.

El plan analítico del estudio está en [analysis_plan.md](../../study/analysis_plan.md).
