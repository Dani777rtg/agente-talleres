# Cómo usé la IA

El código, las pruebas y esta documentación los generó Claude (Anthropic) a partir de una toma de
requerimientos que hice por voz. La paleta de colores la propuso Gemini en Google AI Studio.
Como guía de buenas prácticas se consultaron las skills de PostgreSQL, FastAPI y seguridad del
repositorio Everything Claude Code.

## Lo que decidí o corregí

- Chat web **y** Telegram, con un bot por taller, pensando en pasar luego a WhatsApp.
- Identidad por número: la IA propuso dejar la web sin verificación o sin consultar citas; pedí el
  código por Telegram.
- El personal atiende desde el mismo Telegram, y hay un botón para pedir una persona.
- Entender notas de voz, sin llamadas. La IA usó Whisper en el servidor; lo cambié por Deepgram.
- No dedicar esfuerzo a manejar caídas del proveedor del modelo.
- El cliente frecuente no me parecía un requisito fuerte; se dejó como configuración simple porque
  la prueba lo pide.
- Poder editar clientes, servicios, precios, horarios y usuarios desde el panel.
- Publicarlo unos días en mi servidor y que `CLAUDE.md` no se suba.

## Error que encontraron las pruebas

Tras cinco códigos fallidos, el sistema volvía a enviar un código. Se corrigió antes de seguir.

Al probar con el modelo real el 31 de diciembre, este buscaba las fechas de enero en 2026 y decía que no
había cupo. Ahora el código corrige el año y el modelo recibe el calendario de los próximos días.

## Lo que quedó por fuera

Llamadas, integración con WhatsApp, festivos, varios puestos por taller, recordatorios y cola para el
modelo. Ver "Límites conocidos" en el README.
