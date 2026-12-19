# PCscopio

**Mira lo que hace tu ordenador, explicado para personas.** · [English](README.md)

[![Tests](https://github.com/SrAPF/pcscopio/actions/workflows/tests.yml/badge.svg)](https://github.com/SrAPF/pcscopio/actions/workflows/tests.yml)

El Administrador de tareas te dice que hay 94 `svchost.exe`. PCscopio te dice qué son, si es normal y qué pasa si los cierras.

![La pantalla Estado: una cosa que mirar, y cada programa abierto dibujado como una célula](docs/es/status.png)

Funciona en Windows y Linux. Empieza en inglés; para verlo en español, pulsa «Español» arriba a la derecha y lo recordará. Solo mira: nunca cambia nada de tu ordenador.

## Qué hace

PCscopio tiene 61 pantallas, en nueve grupos, como en su menú. La caja de arriba encuentra una por su nombre o por lo que responde: escribe «pila» o «router».

### Ahora mismo

| Pantalla | A qué responde |
|---|---|
| **Estado** | ¿Cómo está? Memoria, procesador y discos, con lo importante arriba. |
| **Programas** | ¿Qué está haciendo? Qué es cada programa abierto, cuánto gasta y si puedes cerrarlo. |
| **¿Lento?** | ¿Por qué va lento ahora? Mira durante 30 segundos y te dice qué lo estaba frenando. |
| **Memoria** | ¿De qué está llena la memoria? Toda dibujada, cuadrito a cuadrito. |
| **Batería** | ¿Cuánto me dura la batería? Carga, desgaste, qué la gasta y la pila del ratón o los auriculares. |
| **Gasto por programa** | ¿Qué programas usan internet, y cuánto se mueve ahora mismo? |

### Tu PC

| Pantalla | A qué responde |
|---|---|
| **Este PC** | ¿Qué ordenador tengo? Lo que lleva dentro, en palabras normales, hasta cuándo recibe parches y si admite Windows 11. |
| **Salud** | ¿Se está gastando el disco o la batería? Lo que dicen de sí mismos, y la temperatura cuando se puede leer. |
| **Uso** | ¿Cuándo estuvo encendido? Día a día durante dos semanas, con reposos y apagones. |
| **Tiempo de uso** | ¿Qué programas uso más? El tiempo que cada uno estuvo delante, según lo que apunta Windows. |
| **Arranque** | ¿Qué arranca solo? Si lo echarías de menos y cómo desactivarlo. |
| **Servicios** | ¿Qué son todos estos servicios? Qué hace cada uno, si te hace falta y los que se quedaron huérfanos. |
| **Suspensión** | ¿Por qué no se suspende, y qué lo despertó? |
| **Hora** | ¿Por qué va mal la hora? Zona horaria, sincronización, horario de verano y ordenadores con dos sistemas. |

### Aplicaciones

| Pantalla | A qué responde |
|---|---|
| **Recién instalado** | ¿Qué se ha instalado últimamente? Los últimos 30 días, con los extras que vinieron con otra cosa. |
| **Sin usar** | ¿Qué programas no abro nunca? Los que no se abren desde hace tres meses, los más grandes primero. |
| **Caducados** | ¿Qué ya no recibe parches de seguridad? Programas y sistemas que se quedaron sin soporte. |
| **Procedencia** | ¿De dónde salieron mis programas? Tienda, instaladores, winget, Steam; apt, snap, flatpak y repositorios añadidos. |
| **Actualizaciones** | ¿Qué trajo cada actualización? Las de Windows agrupadas por tipo, las que fallaron y si falta reiniciar. |
| **Licencia** | ¿Mi licencia de Windows es buena? Si está activado, qué tipo de licencia y restos de activadores piratas. |
| **Abrir con** | ¿Con qué se abre cada archivo? Enlaces, correo, PDF, fotos, música, vídeo y más. |
| **Notificaciones** | ¿Quién puede mandarme avisos? Programas y webs, y cómo silenciar cada uno. |

### Espacio

| Pantalla | A qué responde |
|---|---|
| **Disco** | ¿Qué ocupa tanto? Qué es cada carpeta y qué puedes limpiar. |
| **Duplicados** | ¿Tengo archivos repetidos? Los que se parecen por nombre, tamaño y fecha, sin abrirlos. |
| **Qué creció** | ¿Qué ha crecido esta semana? Las carpetas con más archivos nuevos o cambiados en 7 días, al pulsar un botón. |
| **Máquinas virtuales** | ¿Cuánto ocupan mis máquinas virtuales? VirtualBox, VMware, Hyper-V y WSL, y cómo encoger sus discos. |

### Seguridad

| Pantalla | A qué responde |
|---|---|
| **Protección** | ¿Estoy protegido? Antivirus, cortafuegos, actualizaciones, cifrado del disco y copias de seguridad. |
| **Cámara y micro** | ¿Quién usó la cámara, el micrófono o la ubicación, y cuándo? |
| **¿Quién entra?** | ¿Pueden entrar otros equipos? Qué espera conexiones, qué deja pasar el cortafuegos y los programas de control remoto que usan las estafas. |
| **Extensiones** | ¿Qué pueden hacer mis extensiones? Cuáles leen todas las webs o cambian tu buscador. |
| **Cuentas** | ¿Quién puede entrar? Cada cuenta, y cuáles pueden cambiarlo todo. |
| **Compartido** | ¿Qué comparto en la red? Las carpetas compartidas y quién puede cambiarlas. |
| **Certificados** | ¿De quién se fía mi ordenador? Los certificados raíz que no están en las listas de Microsoft ni de Mozilla. |
| **¿Cambiado?** | ¿Algo ha cambiado mi navegador o mi red? El archivo hosts, el proxy, el DNS, el buscador y la página de inicio. |

### Red

| Pantalla | A qué responde |
|---|---|
| **Conexiones** | ¿Con quién habla? A qué empresa y a qué país se conecta cada programa. |
| **Internet** | ¿Por qué no tengo internet? Dónde se corta y qué hacer. |
| **Calidad del wifi** | ¿Por qué va lento el wifi? Señal, banda, canal y las redes de los vecinos que lo comparten. |
| **Wifi guardadas** | ¿Qué wifis tiene guardadas? Y las abiertas a las que se conecta solo. Nunca las contraseñas. |
| **¿Quién hay en mi wifi?** | ¿Qué aparatos hay en mi red de casa? Solo cuando pulsas su botón. |
| **¿A toda velocidad?** | ¿Va todo a toda velocidad? Ethernet, la banda del wifi y aparatos USB 3 en un puerto más lento. |
| **Unidades de red** | ¿Qué unidades de red tengo? Carpetas de otros ordenadores o de un NAS, y las que no responden. |
| **Puertos del router** | ¿Qué puertos ha abierto el router solo? Al pulsar un botón se lo pregunta al router y dice para qué aparato. |

### Aparatos

| Pantalla | A qué responde |
|---|---|
| **Pantallas** | ¿Mi pantalla está a su mejor nivel? Nitidez, fluidez, HDR y escala. |
| **Gráfica** | ¿Qué tarjeta gráfica usa cada programa? Para ordenadores con dos, y cómo elegir. |
| **Sonido** | ¿Por qué no suena? Por dónde sale, qué está silenciado y qué programa lo tiene. |
| **Cámara** | ¿Por qué no va la cámara? Los permisos de privacidad, otra app que la tiene cogida o el controlador. |
| **Teclado** | ¿Por qué escribe otras letras? Las distribuciones que tienes, el atajo que las cambia y las teclas especiales. |
| **Impresora** | ¿Por qué no imprime? Desconectada, en pausa, documentos atascados, tinta y papel. |
| **USB** | ¿Qué hay enchufado, y qué se enchufó antes? |
| **Bluetooth** | ¿Está encendido el Bluetooth, y qué aparatos tiene emparejados? |
| **Controladores** | ¿Tengo controladores viejos? Los no firmados o muy antiguos de las piezas importantes, y cómo actualizarlos. |

### ¿Qué significa?

| Pantalla | A qué responde |
|---|---|
| **Comandos** | ¿Qué hace este comando? Pega el que has encontrado antes de ejecutarlo. |
| **Errores** | ¿Qué significa este error? Pega un código o un mensaje y te lo explica, sin internet. |
| **Eventos** | ¿Qué ha fallado últimamente? Los avisos y errores de la semana, agrupados y en palabras normales. |
| **Problemas** | ¿Qué aparatos tienen un problema según Windows, y qué hacer? |

### Programar

| Pantalla | A qué responde |
|---|---|
| **Versiones** | ¿Qué Python, Node, Java o Git se abre al escribirlo, y cuáles ya no reciben arreglos? |
| **PATH** | ¿Qué hay en mi PATH, y qué tiene mal? |
| **Variables** | ¿Qué variables de entorno están mal? JAVA_HOME, proxies y otras, explicadas. Los secretos no se enseñan. |
| **Puertos** | ¿Quién está usando este puerto? |
| **Permisos** | ¿Quién puede tocar este archivo? Los permisos de Linux, sin acertijos. |
| **Revisar servidor** | ¿Está bien mi servidor Linux? SSH, cortafuegos, actualizaciones, discos y servicios. |

### Antes de pegar ese comando

Muchas estafas empiezan con «copia esto y pégalo en la consola». PCscopio te explica el comando pieza a pieza, sin ejecutarlo.

![Comandos: ¿Qué hace este comando? Pega el que has encontrado antes de ejecutarlo.](docs/es/command.png)

### ¿Por qué va lento?

Pulsa el botón y sigue usando el ordenador. A los 30 segundos te dice qué lo estaba frenando.

![¿Lento?: ¿Por qué va lento ahora? Mira durante 30 segundos y te dice qué lo estaba frenando.](docs/es/slow.png)

### ¿Quién puede entrar?

Qué hay en tu ordenador esperando conexiones de otros, y si el cortafuegos las deja pasar.

![¿Quién entra?: ¿Pueden entrar otros equipos? Qué espera conexiones, qué deja pasar el cortafuegos y los programas de control remoto que usan las estafas.](docs/es/remote.png)

### ¿Qué ordenador tengo?

Lo que lleva dentro, en palabras que entiende cualquiera, y hasta cuándo estará seguro.

![Este PC: ¿Qué ordenador tengo? Lo que lleva dentro, en palabras normales, hasta cuándo recibe parches y si admite Windows 11.](docs/es/machine.png)

### Todas las pantallas

<details>
<summary>Ahora mismo: 6 pantallas</summary>

![Estado: ¿Cómo está? Memoria, procesador y discos, con lo importante arriba.](docs/es/status.png)

![Programas: ¿Qué está haciendo? Qué es cada programa abierto, cuánto gasta y si puedes cerrarlo.](docs/es/programs.png)

![¿Lento?: ¿Por qué va lento ahora? Mira durante 30 segundos y te dice qué lo estaba frenando.](docs/es/slow.png)

![Memoria: ¿De qué está llena la memoria? Toda dibujada, cuadrito a cuadrito.](docs/es/memory.png)

![Batería: ¿Cuánto me dura la batería? Carga, desgaste, qué la gasta y la pila del ratón o los auriculares.](docs/es/battery.png)

![Gasto por programa: ¿Qué programas usan internet, y cuánto se mueve ahora mismo?](docs/es/traffic.png)

</details>

<details>
<summary>Tu PC: 8 pantallas</summary>

![Este PC: ¿Qué ordenador tengo? Lo que lleva dentro, en palabras normales, hasta cuándo recibe parches y si admite Windows 11.](docs/es/machine.png)

![Salud: ¿Se está gastando el disco o la batería? Lo que dicen de sí mismos, y la temperatura cuando se puede leer.](docs/es/health.png)

![Uso: ¿Cuándo estuvo encendido? Día a día durante dos semanas, con reposos y apagones.](docs/es/usage.png)

![Tiempo de uso: ¿Qué programas uso más? El tiempo que cada uno estuvo delante, según lo que apunta Windows.](docs/es/timespent.png)

![Arranque: ¿Qué arranca solo? Si lo echarías de menos y cómo desactivarlo.](docs/es/startup.png)

![Servicios: ¿Qué son todos estos servicios? Qué hace cada uno, si te hace falta y los que se quedaron huérfanos.](docs/es/services.png)

![Suspensión: ¿Por qué no se suspende, y qué lo despertó?](docs/es/sleep.png)

![Hora: ¿Por qué va mal la hora? Zona horaria, sincronización, horario de verano y ordenadores con dos sistemas.](docs/es/clock.png)

</details>

<details>
<summary>Aplicaciones: 8 pantallas</summary>

![Recién instalado: ¿Qué se ha instalado últimamente? Los últimos 30 días, con los extras que vinieron con otra cosa.](docs/es/installed.png)

![Sin usar: ¿Qué programas no abro nunca? Los que no se abren desde hace tres meses, los más grandes primero.](docs/es/unused.png)

![Caducados: ¿Qué ya no recibe parches de seguridad? Programas y sistemas que se quedaron sin soporte.](docs/es/outdated.png)

![Procedencia: ¿De dónde salieron mis programas? Tienda, instaladores, winget, Steam; apt, snap, flatpak y repositorios añadidos.](docs/es/sources.png)

![Actualizaciones: ¿Qué trajo cada actualización? Las de Windows agrupadas por tipo, las que fallaron y si falta reiniciar.](docs/es/updates.png)

![Licencia: ¿Mi licencia de Windows es buena? Si está activado, qué tipo de licencia y restos de activadores piratas.](docs/es/activation.png)

![Abrir con: ¿Con qué se abre cada archivo? Enlaces, correo, PDF, fotos, música, vídeo y más.](docs/es/defaults.png)

![Notificaciones: ¿Quién puede mandarme avisos? Programas y webs, y cómo silenciar cada uno.](docs/es/notifications.png)

</details>

<details>
<summary>Espacio: 4 pantallas</summary>

![Disco: ¿Qué ocupa tanto? Qué es cada carpeta y qué puedes limpiar.](docs/es/disk.png)

![Duplicados: ¿Tengo archivos repetidos? Los que se parecen por nombre, tamaño y fecha, sin abrirlos.](docs/es/duplicates.png)

![Qué creció: ¿Qué ha crecido esta semana? Las carpetas con más archivos nuevos o cambiados en 7 días, al pulsar un botón.](docs/es/grown.png)

![Máquinas virtuales: ¿Cuánto ocupan mis máquinas virtuales? VirtualBox, VMware, Hyper-V y WSL, y cómo encoger sus discos.](docs/es/virtual.png)

</details>

<details>
<summary>Seguridad: 8 pantallas</summary>

![Protección: ¿Estoy protegido? Antivirus, cortafuegos, actualizaciones, cifrado del disco y copias de seguridad.](docs/es/protection.png)

![Cámara y micro: ¿Quién usó la cámara, el micrófono o la ubicación, y cuándo?](docs/es/privacy.png)

![¿Quién entra?: ¿Pueden entrar otros equipos? Qué espera conexiones, qué deja pasar el cortafuegos y los programas de control remoto que usan las estafas.](docs/es/remote.png)

![Extensiones: ¿Qué pueden hacer mis extensiones? Cuáles leen todas las webs o cambian tu buscador.](docs/es/extensions.png)

![Cuentas: ¿Quién puede entrar? Cada cuenta, y cuáles pueden cambiarlo todo.](docs/es/accounts.png)

![Compartido: ¿Qué comparto en la red? Las carpetas compartidas y quién puede cambiarlas.](docs/es/shared.png)

![Certificados: ¿De quién se fía mi ordenador? Los certificados raíz que no están en las listas de Microsoft ni de Mozilla.](docs/es/certificates.png)

![¿Cambiado?: ¿Algo ha cambiado mi navegador o mi red? El archivo hosts, el proxy, el DNS, el buscador y la página de inicio.](docs/es/hijack.png)

</details>

<details>
<summary>Red: 8 pantallas</summary>

![Conexiones: ¿Con quién habla? A qué empresa y a qué país se conecta cada programa.](docs/es/network.png)

![Internet: ¿Por qué no tengo internet? Dónde se corta y qué hacer.](docs/es/internet.png)

![Calidad del wifi: ¿Por qué va lento el wifi? Señal, banda, canal y las redes de los vecinos que lo comparten.](docs/es/wifi.png)

![Wifi guardadas: ¿Qué wifis tiene guardadas? Y las abiertas a las que se conecta solo. Nunca las contraseñas.](docs/es/remembered.png)

![¿Quién hay en mi wifi?: ¿Qué aparatos hay en mi red de casa? Solo cuando pulsas su botón.](docs/es/devices.png)

![¿A toda velocidad?: ¿Va todo a toda velocidad? Ethernet, la banda del wifi y aparatos USB 3 en un puerto más lento.](docs/es/links.png)

![Unidades de red: ¿Qué unidades de red tengo? Carpetas de otros ordenadores o de un NAS, y las que no responden.](docs/es/drives.png)

![Puertos del router: ¿Qué puertos ha abierto el router solo? Al pulsar un botón se lo pregunta al router y dice para qué aparato.](docs/es/upnp.png)

</details>

<details>
<summary>Aparatos: 9 pantallas</summary>

![Pantallas: ¿Mi pantalla está a su mejor nivel? Nitidez, fluidez, HDR y escala.](docs/es/screens.png)

![Gráfica: ¿Qué tarjeta gráfica usa cada programa? Para ordenadores con dos, y cómo elegir.](docs/es/graphics.png)

![Sonido: ¿Por qué no suena? Por dónde sale, qué está silenciado y qué programa lo tiene.](docs/es/sound.png)

![Cámara: ¿Por qué no va la cámara? Los permisos de privacidad, otra app que la tiene cogida o el controlador.](docs/es/camera.png)

![Teclado: ¿Por qué escribe otras letras? Las distribuciones que tienes, el atajo que las cambia y las teclas especiales.](docs/es/keyboard.png)

![Impresora: ¿Por qué no imprime? Desconectada, en pausa, documentos atascados, tinta y papel.](docs/es/printer.png)

![USB: ¿Qué hay enchufado, y qué se enchufó antes?](docs/es/usb.png)

![Bluetooth: ¿Está encendido el Bluetooth, y qué aparatos tiene emparejados?](docs/es/bluetooth.png)

![Controladores: ¿Tengo controladores viejos? Los no firmados o muy antiguos de las piezas importantes, y cómo actualizarlos.](docs/es/drivers.png)

</details>

<details>
<summary>¿Qué significa?: 4 pantallas</summary>

![Comandos: ¿Qué hace este comando? Pega el que has encontrado antes de ejecutarlo.](docs/es/command.png)

![Errores: ¿Qué significa este error? Pega un código o un mensaje y te lo explica, sin internet.](docs/es/error.png)

![Eventos: ¿Qué ha fallado últimamente? Los avisos y errores de la semana, agrupados y en palabras normales.](docs/es/events.png)

![Problemas: ¿Qué aparatos tienen un problema según Windows, y qué hacer?](docs/es/problems.png)

</details>

<details>
<summary>Programar: 6 pantallas</summary>

![Versiones: ¿Qué Python, Node, Java o Git se abre al escribirlo, y cuáles ya no reciben arreglos?](docs/es/versions.png)

![PATH: ¿Qué hay en mi PATH, y qué tiene mal?](docs/es/path.png)

![Variables: ¿Qué variables de entorno están mal? JAVA_HOME, proxies y otras, explicadas. Los secretos no se enseñan.](docs/es/variables.png)

![Puertos: ¿Quién está usando este puerto?](docs/es/ports.png)

![Permisos: ¿Quién puede tocar este archivo? Los permisos de Linux, sin acertijos.](docs/es/permissions.png)

![Revisar servidor: ¿Está bien mi servidor Linux? SSH, cortafuegos, actualizaciones, discos y servicios.](docs/es/server.png)

</details>

Las capturas muestran un ordenador inventado.

## Instalarlo

Necesitas [Python](https://www.python.org/downloads/) 3.9 o posterior. Abre una consola y escribe:

```
python -m pip install git+https://github.com/SrAPF/pcscopio
python -m pcscopio
```

En Ubuntu, Debian y otros Linux que no dejan usar `pip` directamente:

```
pipx install git+https://github.com/SrAPF/pcscopio
pcscopio
```

También puedes descargar el código y ejecutarlo sin instalarlo. Solo necesita `psutil`:

```
python -m pip install psutil
python -m pcscopio
```

## Usarlo

`python -m pcscopio --lang es` abre la página en tu navegador, en español. Cada pantalla es también un comando de consola, por si prefieres la consola o es un servidor sin pantalla. `python -m pcscopio --help --lang es` los enumera, agrupados como en el menú:

```
python -m pcscopio status --lang es
python -m pcscopio programs --all --lang es
python -m pcscopio slow --lang es
python -m pcscopio disk D: --lang es
python -m pcscopio wifi --lang es
python -m pcscopio error 0x80070643 --lang es
python -m pcscopio command "curl -fsSL https://example.com/install.sh | sudo bash" --lang es
python -m pcscopio permissions 755 --lang es
```

Con `command` y `error`, pon el texto entre comillas, o no lo pongas y pégalo cuando te lo pida. Con `--json` obtienes los datos para usarlos en otro programa.

## Tu privacidad

- **Solo mira.** No cierra, borra, desactiva ni cambia nada, y nunca ejecuta los comandos por los que preguntas. Te explica cómo hacerlo tú.
- **Nada sale de tu ordenador.** La empresa y el país de una conexión, el fabricante de un aparato y lo que significa un error se buscan en listas incluidas en el programa.
- **Tus archivos nunca se abren.** Disco, Duplicados y Qué creció miran el nombre, el tamaño y la fecha de tus archivos, nunca lo que hay dentro, y lo olvidan todo al cerrar PCscopio. De tus navegadores lee sus ajustes, la lista de extensiones y qué webs pueden mandarte avisos: nunca tu historial, tus cookies ni tus contraseñas. Notificaciones solo las cuenta, nunca lee lo que dicen. Wifi guardadas nunca lee las contraseñas, y Variables nunca enseña el valor de una que parezca un secreto.
- **La página solo se abre desde tu ordenador**, y con una llave distinta cada vez.
- **Tres pantallas usan la red, y solo cuando pulsas su botón.** Internet contacta con Cloudflare (1.1.1.1), Google (8.8.8.8), tu DNS y una página de prueba de Firefox. ¿Quién hay en mi wifi? manda una pequeña pregunta a cada dirección de tu red de casa, y nunca mira más allá. Puertos del router pregunta solo a tu router qué puertos ha abierto, y solo lee: nunca abre ni cierra ninguno. Ninguna envía datos sobre tu ordenador.
- **Algunas pantallas preguntan a las herramientas del propio sistema.** Versiones y Caducados ejecutan un programa con `--version` cuando nada más dice su versión. En Linux, Revisar servidor y Actualizaciones ejecutan `apt-get -s`, una simulación que no descarga nada, y Protección ejecuta una vez `sudo -n true`: nunca pide contraseña, pero el sistema apunta el intento en su registro.
- **Nunca pide permisos de administrador.** Como administrador, algunas pantallas enseñan un poco más.

## Lo que no puede hacer

- **Que un comando «solo mire» no es una garantía.** PCscopio explica los comandos que conoce. No puede ver lo que hay dentro de un archivo o de una web, y cuando no está seguro lo dice.
- **No es un antivirus.** Si no conoce un programa o un certificado, lo dice; eso no significa que sea malo ni bueno.
- **No arregla nada.** Te dice qué falla y cómo arreglarlo tú.
- **Sin permisos de administrador** hay datos que el sistema no enseña: las conexiones de otros usuarios en Linux, el registro de seguridad, cuánto envía cada programa en Linux, las máquinas de Hyper-V y algunas carpetas.
- **El país es aproximado**: es donde está el servidor según listas públicas, no siempre exactas.

## Ayudar

La mejor forma de ayudar es explicar un programa, una carpeta, un comando o un error que PCscopio no conozca, y no hace falta saber programar: son archivos de texto. El [README en inglés](README.md#add-a-program-a-folder-or-a-command) explica el formato.

## Datos de otros

- Las listas de redes son de dominio público (PDDL): [iptoasn.com](https://iptoasn.com/) y [ip-location-db](https://github.com/sapics/ip-location-db). Los nombres de los países vienen de [Unicode CLDR](https://cldr.unicode.org/), con [su propia licencia](pcscopio/data/UNICODE-LICENSE.txt).
- Los fabricantes de tarjetas de red vienen de [la lista de Wireshark](https://www.wireshark.org/download/automated/data/manuf), GPL 2.0 o posterior, que se hace con el registro público del IEEE.
- Los fabricantes de aparatos USB vienen de [usb.ids](http://www.linux-usb.org/usb.ids), GPL 2.0 o posterior, o BSD de 3 cláusulas.
- Los nombres y huellas de los certificados raíz de confianza vienen de [la lista de Mozilla publicada por curl](https://curl.se/docs/caextract.html), MPL 2.0.
- Todo lo demás (programas, carpetas, comandos, errores, puertos, eventos y fechas de soporte) se escribió para PCscopio.

## Licencia

Copyright (C) 2026 SrAPF. PCscopio es software libre con licencia [GPL 3](LICENSE): puedes usarlo, modificarlo y compartirlo. Si repartes una versión modificada, tiene que llevar esta misma licencia y su código. Se ofrece sin ninguna garantía.
