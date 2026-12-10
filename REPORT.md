# Informe: reconstrucción del fuente `.klc` desde el binario

## 1. Resumen

El DLL de `amd64` del paquete 1.0.3.4 (PE32+, 7 168 B, tres secciones) se decodificó entero: se
localizó `KBDTABLES`, se leyeron sus cuatro tablas `VK_TO_WCHARS`, los modificadores, los nombres de
tecla y los mapas de exploración, y con todo eso se generó `ixayawto.klc`.

La validación es **comparación de tablas**, no compilación: aquí no hay forma de recompilar ni de
probar el teclado a mano, así que la prueba es que la matriz `(tecla virtual, estado) → carácter`
del `.klc` sea idéntica, celda a celda, a la del binario.

* 50 filas `LAYOUT`, **250 celdas comparadas, 0 diferencias**, en las cuatro arquitecturas.
* Los cuatro binarios del paquete producen un `.klc` **byte a byte idéntico**
  (`sha256 7fe87f96…2bc9b9`, 5 878 B), lo que además prueba que la extracción no depende de la
  arquitectura.
* 19 teclas del binario no llevan fila `LAYOUT` por diseño del formato; están listadas con sus
  valores exactos en la sección 6.1.

## 2. Corrección sobre la medición previa

El encargo partía de una lectura de `KBDTABLES` en la que `pDeadKey` apuntaba a `0x1110`. Eso **no
es así**: `kbd.h` pone `pCharModifiers` como primer campo, y al decodificar la estructura completa:

| Desplazamiento | Campo | Valor en el DLL de `amd64` |
|---|---|---|
| `0x00` | `pCharModifiers` | `0x1070` → `MODIFIERS` |
| `0x08` | `pVkToWcharTable` | `0x1110` → **array de tablas**, no dead keys |
| `0x10` | `pDeadKey` | **`NULL`** |
| `0x18` | `pKeyNames` | `0x16e0` (51 entradas) |
| `0x20` | `pKeyNamesExt` | `0x1300` (22 entradas) |
| `0x28` | `pKeyNamesDead` | `NULL` |
| `0x30` | `pusVSCtoVK` | `0x1200` (128 entradas) |
| `0x38` | `bMaxVSCtoVK` | `0x7f` |
| `0x40` | `pVSCtoVK_E0` | `0x1160` (38 entradas) |
| `0x48` | `pVSCtoVK_E1` | `0x1068` (1 entrada) |
| `0x50` | `fLocaleFlags` | `0x00010001` (`KLLF_ALTGR` + versión 1) |
| `0x54` | `nLgMax`, `cbLgEntry` | `0`, `0` |
| `0x58` | `pLigature` | `NULL` |

Consecuencia directa: **este teclado no tiene dead keys**. El valor `0xF000` que aparece por todas
partes en las tablas es `WCH_NONE` («ningún carácter en este estado»), no `WCH_DEAD` (`0xF001`). No
hay, por tanto, sección `DEADKEY` en el `.klc` y no hay dead keys encadenadas que documentar. El
extractor implementa y prueba ese camino igualmente (ver sección 7).

Los caracteres que interesaban están todos en la tabla de cinco estados: `é`/`É` en `E`,
`ñ`/`Ñ` en `N`, `á`/`Á` en `A`, `í`/`Í`, `ó`/`Ó`, `ú`/`Ú`, más `€` en `2` y `£` en `4`, todos con
`AltGr`.

## 3. Cómo se localiza `KBDTABLES` en cada binario

| Binario | Formato | `KbdLayerDescriptor` | Cómo se llega a las tablas |
|---|---|---|---|
| `amd64` | PE32+ | `48 8D 05 61 F1 FF FF C3` | `lea rax,[rip-0xE9F]` → RVA `0x1000` |
| `i386` | PE32 | `B8 …` | `mov eax, imm32` → RVA `0x1718` |
| `wow64` | PE32 | `B8 …` | `mov eax, imm32` → RVA `0x19A8` |
| `ia64` | PE32+ | bundle `movl` | no se decodifica el *thunk*: búsqueda por firma estructural → RVA `0x29D0` |

Dos detalles que el lector ingenuo no cubre:

* **`wow64` usa punteros de 8 bytes dentro de un PE32.** `kbd.h` declara estos campos
  `KBD_LONG_POINTER __ptr64`, así que el ancho de puntero no se deduce del *magic* de la cabecera
  opcional. El extractor prueba 8 y 4 bytes y acepta el que produce tablas coherentes.
* **`ia64` no se resuelve siguiendo el código.** Se busca una `KBDTABLES` cuya tabla `VK_TO_BIT` sea
  `Shift→1, Ctrl→2, Alt→4` y cuyas tablas de caracteres tengan terminador y `cbSize = 2 + 2·n`.
  La prueba de que el hallazgo es correcto es que produce el mismo `.klc` que los otros tres.

## 4. Estructura de las tablas

* `MODIFIERS`: `pVkToBit` = `{0x10→1, 0x11→2, 0x12→4}`, `wMaxModBits = 7`,
  `ModNumber = [0, 1, 2, 15, 15, 15, 3, 4]`.
  `15` es `SHFT_INVALID`: los estados `Shift+Ctrl` (3), `Alt` (4) y `5` **no producen carácter**.
  Los estados reales son `0, 1, 2, 6, 7`, y así se declaran en `SHIFTSTATE`.
* Cuatro tablas `VK_TO_WCHARS`, agrupadas por número de modificadores:

| Tabla | Estados | Teclas | Contenido |
|---|---|---|---|
| `0x10d8` | 1 | 10 | teclado numérico `0`–`9` |
| `0x1088` | 2 | 5 | `TAB`, `+`, `/`, `*`, `-` |
| `0x10b0` | 3 | 4 | `BACK`, `ESCAPE`, `RETURN`, `CANCEL` (caracteres de control) |
| `0x1470` | 5 | 50 | dígitos, letras, signos, `SPACE`, `DECIMAL` |

## 5. Matriz completa extraída del binario

Estados: `0` base, `1` Shift, `2` Ctrl, `6` Ctrl+Alt (`AltGr`), `7` Shift+Ctrl+Alt.
`—` es `WCH_NONE` (ningún carácter). `Cap`: `1` = afectada por Bloq Mayús, `5` = además `AltGr`
respeta el bloqueo.

| VK | name | SC | Cap | state 0 | state 1 | state 2 | state 6 | state 7 |
|---|---|---|---|---|---|---|---|---|
| 03 | CANCEL | — | 0 | U+0003 | U+0003 | U+0003 | — | — |
| 08 | BACK | 0e | 0 | U+0008 | U+0008 | U+007F | — | — |
| 09 | TAB | 0f | 0 | U+0009 | U+0009 | — | — | — |
| 0D | RETURN | 1c | 0 | U+000D | U+000D | U+000A | — | — |
| 1B | ESCAPE | 01 | 0 | U+001B | U+001B | U+001B | — | — |
| 20 | SPACE | 39 | 0 |   (U+0020) |   (U+0020) |   (U+0020) | — | — |
| 30 | 0 | 0b | 0 | 0 (U+0030) | ) (U+0029) | — | — | — |
| 31 | 1 | 02 | 0 | 1 (U+0031) | ! (U+0021) | — | — | — |
| 32 | 2 | 03 | 0 | 2 (U+0032) | @ (U+0040) | — | € (U+20AC) | — |
| 33 | 3 | 04 | 0 | 3 (U+0033) | # (U+0023) | — | — | — |
| 34 | 4 | 05 | 0 | 4 (U+0034) | $ (U+0024) | — | £ (U+00A3) | — |
| 35 | 5 | 06 | 0 | 5 (U+0035) | % (U+0025) | — | — | — |
| 36 | 6 | 07 | 0 | 6 (U+0036) | ^ (U+005E) | — | — | — |
| 37 | 7 | 08 | 0 | 7 (U+0037) | & (U+0026) | — | — | — |
| 38 | 8 | 09 | 0 | 8 (U+0038) | * (U+002A) | — | — | — |
| 39 | 9 | 0a | 0 | 9 (U+0039) | ( (U+0028) | — | — | — |
| 41 | A | 1e | 5 | a (U+0061) | A (U+0041) | — | á (U+00E1) | Á (U+00C1) |
| 42 | B | 30 | 1 | b (U+0062) | B (U+0042) | — | — | — |
| 43 | C | 2e | 1 | c (U+0063) | C (U+0043) | — | — | — |
| 44 | D | 20 | 1 | d (U+0064) | D (U+0044) | — | — | — |
| 45 | E | 12 | 5 | e (U+0065) | E (U+0045) | — | é (U+00E9) | É (U+00C9) |
| 46 | F | 21 | 1 | f (U+0066) | F (U+0046) | — | — | — |
| 47 | G | 22 | 1 | g (U+0067) | G (U+0047) | — | — | — |
| 48 | H | 23 | 1 | h (U+0068) | H (U+0048) | — | — | — |
| 49 | I | 17 | 5 | i (U+0069) | I (U+0049) | — | í (U+00ED) | Í (U+00CD) |
| 4A | J | 24 | 1 | j (U+006A) | J (U+004A) | — | — | — |
| 4B | K | 25 | 1 | k (U+006B) | K (U+004B) | — | — | — |
| 4C | L | 26 | 1 | l (U+006C) | L (U+004C) | — | — | — |
| 4D | M | 32 | 1 | m (U+006D) | M (U+004D) | — | — | — |
| 4E | N | 31 | 5 | n (U+006E) | N (U+004E) | — | ñ (U+00F1) | Ñ (U+00D1) |
| 4F | O | 18 | 5 | o (U+006F) | O (U+004F) | — | ó (U+00F3) | Ó (U+00D3) |
| 50 | P | 19 | 1 | p (U+0070) | P (U+0050) | — | — | — |
| 51 | Q | 10 | 1 | q (U+0071) | Q (U+0051) | — | — | — |
| 52 | R | 13 | 1 | r (U+0072) | R (U+0052) | — | — | — |
| 53 | S | 1f | 1 | s (U+0073) | S (U+0053) | — | — | — |
| 54 | T | 14 | 1 | t (U+0074) | T (U+0054) | — | — | — |
| 55 | U | 16 | 5 | u (U+0075) | U (U+0055) | — | ú (U+00FA) | Ú (U+00DA) |
| 56 | V | 2f | 1 | v (U+0076) | V (U+0056) | — | — | — |
| 57 | W | 11 | 1 | w (U+0077) | W (U+0057) | — | — | — |
| 58 | X | 2d | 1 | x (U+0078) | X (U+0058) | — | — | — |
| 59 | Y | 15 | 1 | y (U+0079) | Y (U+0059) | — | — | — |
| 5A | Z | 2c | 1 | z (U+007A) | Z (U+005A) | — | — | — |
| 60 | NUMPAD0 | — | 0 | 0 (U+0030) | — | — | — | — |
| 61 | NUMPAD1 | — | 0 | 1 (U+0031) | — | — | — | — |
| 62 | NUMPAD2 | — | 0 | 2 (U+0032) | — | — | — | — |
| 63 | NUMPAD3 | — | 0 | 3 (U+0033) | — | — | — | — |
| 64 | NUMPAD4 | — | 0 | 4 (U+0034) | — | — | — | — |
| 65 | NUMPAD5 | — | 0 | 5 (U+0035) | — | — | — | — |
| 66 | NUMPAD6 | — | 0 | 6 (U+0036) | — | — | — | — |
| 67 | NUMPAD7 | — | 0 | 7 (U+0037) | — | — | — | — |
| 68 | NUMPAD8 | — | 0 | 8 (U+0038) | — | — | — | — |
| 69 | NUMPAD9 | — | 0 | 9 (U+0039) | — | — | — | — |
| 6A | MULTIPLY | 37 | 0 | * (U+002A) | * (U+002A) | — | — | — |
| 6B | ADD | 4e | 0 | + (U+002B) | + (U+002B) | — | — | — |
| 6D | SUBTRACT | 4a | 0 | - (U+002D) | - (U+002D) | — | — | — |
| 6E | DECIMAL | 53 | 0 | . (U+002E) | . (U+002E) | — | — | — |
| 6F | DIVIDE | — | 0 | / (U+002F) | / (U+002F) | — | — | — |
| BA | OEM_1 | 27 | 0 | ; (U+003B) | : (U+003A) | — | — | — |
| BB | OEM_PLUS | 0d | 0 | = (U+003D) | + (U+002B) | — | — | — |
| BC | OEM_COMMA | 33 | 0 | , (U+002C) | < (U+003C) | — | — | — |
| BD | OEM_MINUS | 0c | 0 | - (U+002D) | _ (U+005F) | — | — | — |
| BE | OEM_PERIOD | 34 | 0 | . (U+002E) | > (U+003E) | — | — | — |
| BF | OEM_2 | 35 | 0 | / (U+002F) | ? (U+003F) | — | — | — |
| C0 | OEM_3 | 28 | 0 | ' (U+0027) | " (U+0022) | — | — | — |
| DB | OEM_4 | 1a | 0 | [ (U+005B) | { (U+007B) | — | — | — |
| DC | OEM_5 | 56 | 0 | ` (U+0060) | ~ (U+007E) | — | — | — |
| DD | OEM_6 | 1b | 0 | ] (U+005D) | } (U+007D) | — | — | — |
| DE | OEM_7 | 2b | 0 | \ (U+005C) | \| (U+007C) | — | — | — |
| DF | OEM_8 | 29 | 0 | § (U+00A7) | ± (U+00B1) | — | — | — |

## 6. Casos raros y decisiones

### 6.1 Las 19 teclas sin fila `LAYOUT`

El formato `.klc` no las lleva en `LAYOUT`: el compilador las añade desde su plantilla interna, y
así se ve en cualquier fuente generada por él. Están en el binario y aquí quedan documentadas con
sus valores exactos:

| VK | Tecla | Tabla | Valores (estados 0,1,2,6,7) |
|---|---|---|---|
| `03` | `CANCEL` | 3 estados | `U+0003` ×3, — , — |
| `08` | `BACK` | 3 estados | `U+0008`, `U+0008`, `U+007F`, — , — |
| `09` | `TAB` | 2 estados | `U+0009`, `U+0009`, — , — , — |
| `0D` | `RETURN` | 3 estados | `U+000D`, `U+000D`, `U+000A`, — , — |
| `1B` | `ESCAPE` | 3 estados | `U+001B` ×3, — , — |
| `60`–`69` | `NUMPAD0`–`NUMPAD9` | 1 estado | dígito correspondiente, — , — , — , — |
| `6A` | `MULTIPLY` | 2 estados | `*`, `*`, — , — , — |
| `6B` | `ADD` | 2 estados | `+`, `+`, — , — , — |
| `6D` | `SUBTRACT` | 2 estados | `-`, `-`, — , — , — |
| `6F` | `DIVIDE` | 2 estados | `/`, `/`, — , — , — |

`CANCEL` y `DIVIDE` no tienen además código de exploración propio en `pusVSCtoVK` (sólo se alcanzan
con prefijo `E0`), de modo que ni escribiéndolas a mano cabrían en una columna `SC` del `.klc`.

### 6.2 `SPACE` sí lleva fila, y con tres caracteres

La fila es `39 SPACE 0 0020 0020 0020 -1 -1`: el binario da espacio en base, Shift y Ctrl. Es
información del `LAYOUT` original, no una plantilla, así que se reproduce tal cual.

### 6.3 `DECIMAL` vive en el código de exploración `53`

`VK_DECIMAL` (`6E`) no aparece en `pusVSCtoVK`; el `.klc` lo sitúa en `53`, la tecla «Supr/`.` del
bloque numérico. Es la convención del propio compilador (en sus fuentes exportadas la fila es
siempre `53 DECIMAL`), y no un valor inventado: los caracteres salen de la tabla de 5 estados del
binario (`.`, `.`, — , — , —).

### 6.4 El mapa de exploración es latinoamericano, no estadounidense

No es un detalle cosmético: la posición de los signos cambia.

| SC | VK | Base / Shift |
|---|---|---|
| `29` | `OEM_8` | `§` / `±` |
| `2b` | `OEM_7` | `\` / `\|` |
| `56` | `OEM_5` | `` ` `` / `~` |

En un teclado estadounidense esas tres posiciones son `` ` ``/`~`, `\`/`|` y `}`. El `.klc`
reproduce el binario, no la costumbre.

### 6.5 Nombre y marcas

* `KBD ixayawto "IxayaWtoM"`, `COMPANY "Ixaya"`, copyright de Ixaya, `LOCALENAME "en-US"`,
  `LOCALEID "00000409"` — los mismos valores de localización que el original. `DESCRIPTIONS` repite
  el nombre corto: `0409 IxayaWtoM`.
* El producto es **IxayaWtoM** (nombre largo: *IxayaWtoM Keyboard*). El nombre largo vive en el
  README, no en el `.klc`: el campo identificador del `KBD` es el nombre de proyecto del compilador,
  está limitado a **8 caracteres sin espacios** y de él salen también los nombres del DLL y del
  paquete. El dueño fijó el identificador en `ixayawto` (8 caracteres) el 10 de diciembre de 2026,
  con lo que el fuente se queda dentro del límite; la primera reconstrucción llevaba `ixayawtom`
  (9 caracteres), que ese límite podía rechazar.
* `KEYNAME_EXT` sale con **20 de las 22** entradas del binario: las dos teclas de sistema cuyos
  nombres de fábrica contienen una marca de terceros se emiten **sin nombre**. El nombre lo pone el
  sistema operativo; es la única forma de no publicar la marca sin inventar un nombre nuevo.
* El nombre anterior del layout también contenía una marca ajena. El fuente publicado no la
  incluye.

### 6.6 Lo que el `.klc` no puede expresar

* **La agrupación en tablas por número de modificadores.** El `.klc` declara estados, no tablas: al
  recompilar, el compilador decidirá por su cuenta cuántas tablas hace y de qué tamaño. El reparto
  `1 / 2 / 3 / 5` del binario es observable aquí, pero no viene del `.klc`.
* **El orden y los comentarios del autor.** Perdidos con el fuente original. Los comentarios del
  `.klc` generado son nombres Unicode calculados, no los que escribió nadie.
* **Las filas de teclado numérico y de control** (sección 6.1).

## 7. Validación ejecutada

Comparación de tablas en las cuatro arquitecturas — misma orden, misma salida:

```
$ for a in amd64 i386 ia64 wow64; do
      python3 kbd2klc.py /tmp/pkg/$a/*.dll -o /tmp/f_$a.klc -q
      python3 kbd2klc.py /tmp/pkg/$a/*.dll --verify /tmp/f_$a.klc -q | head -4
  done

verify      /tmp/f_amd64.klc
            shift states: binary [0, 1, 2, 6, 7] / .klc [0, 1, 2, 6, 7]
            LAYOUT rows: 50, cells compared: 250
            no differences
-- idéntico para i386, ia64 y wow64 --
```

Y los cuatro ficheros, idénticos entre sí:

```
7fe87f96cf47f9ab48796336ec86c0fed8badfd76bf2a07c086f04553a2bc9b9  /tmp/f_amd64.klc
7fe87f96cf47f9ab48796336ec86c0fed8badfd76bf2a07c086f04553a2bc9b9  /tmp/f_i386.klc
7fe87f96cf47f9ab48796336ec86c0fed8badfd76bf2a07c086f04553a2bc9b9  /tmp/f_ia64.klc
7fe87f96cf47f9ab48796336ec86c0fed8badfd76bf2a07c086f04553a2bc9b9  /tmp/f_wow64.klc
7fe87f96cf47f9ab48796336ec86c0fed8badfd76bf2a07c086f04553a2bc9b9  ixayawto.klc
```

El `.klc` publicado (`ixayawto.klc`) tiene 5 878 B y sale idéntico desde los cuatro binarios.

`--verify` incluye además comprobaciones estructurales («lint») que el compilador haría: estados
declarados, códigos de exploración únicos, número de celdas por fila, valores `Cap` conocidos y
dead keys usadas que tengan su sección. Salida: `result: OK`.

Pruebas unitarias: `python3 -m unittest discover -s tests -v` → **5 pruebas, OK**. Cubren el camino
de dead keys con tablas sintéticas (el binario real no tiene ninguna, así que ese camino no se puede
ejercitar con él), el filtrado de marcas en los nombres de tecla y la ida y vuelta de celdas.

## 8. Límites, dichos por delante

1. **No se ha compilado el `.klc`.** Aquí no hay compilador ni sistema donde cargar la distribución:
   la equivalencia está demostrada como equivalencia de tablas, que es lo que se puede demostrar.
2. **No se ha probado el teclado a mano.** Ninguna tecla de este informe se pulsó.
3. **No es el fichero original.** Es un equivalente funcional; ver README.
4. La ruta de dead keys del extractor está implementada y probada con tablas sintéticas, **no** con
   un binario real, porque éste no las usa.
