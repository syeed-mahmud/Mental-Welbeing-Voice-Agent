> For clean Markdown of any page, append .md to the page URL.
> For a complete documentation index, see https://dev.hume.ai/llms.txt.
> For full documentation content, see https://dev.hume.ai/llms-full.txt.

# Speech prosody

<Callout intent="warning">
  **The Expression Measurement API is being sunset.**

  * **May 14, 2026** - Last day to create new jobs through the Playground
  * **June 14, 2026** - Last day to use the API and download job results
</Callout>

The speech prosody model measures 48 dimensions of emotional expression from the non-linguistic qualities of speech, specifically
how something is said rather than what is said. It analyzes pitch, pace, intensity, and other vocal characteristics
to capture emotional nuances in audio and video. Recommended input filetypes: `.wav`, `.mp3`, `.mp4`.

## Job configuration

### Batch API

The following parameters are available when configuring the prosody model for [Batch API](/docs/expression-measurement/rest) jobs.

<table>
  <tbody>
    <tr>
      <th width="22%">
        Parameter
      </th>

      <th width="14%">
        Type
      </th>

      <th width="14%">
        Default
      </th>

      <th>
        Description
      </th>
    </tr>

    <tr>
      <td>
        [`granularity`](/reference/expression-measurement-api/batch/start-inference-job#request.body.models.prosody.granularity)
      </td>

      <td>
        string
      </td>

      <td>
        `utterance`
      </td>

      <td>
        Level at which predictions are generated. One of 

        `word`

        , 

        `sentence`

        , 

        `utterance`

        , or 

        `conversational_turn`

        .
      </td>
    </tr>

    <tr>
      <td>
        [`identify_speakers`](/reference/expression-measurement-api/batch/start-inference-job#request.body.models.prosody.identify_speakers)
      </td>

      <td>
        boolean
      </td>

      <td>
        `false`
      </td>

      <td>
        When enabled, identifies and labels different speakers in the audio (speaker diarization).
      </td>
    </tr>

    <tr>
      <td>
        [`window`](/reference/expression-measurement-api/batch/start-inference-job#request.body.models.prosody.window)
      </td>

      <td>
        object
      </td>

      <td>
        —
      </td>

      <td>
        Sliding window job configuration with 

        `length`

         (seconds, min 0.5) and 

        `step`

         (seconds, min 0.5). Useful for analyzing long audio at regular intervals instead of natural speech boundaries.
      </td>
    </tr>
  </tbody>
</table>

### Streaming API

The prosody model is not configurable in the [Streaming API](/docs/expression-measurement/websocket). Enable it by
passing an empty object:

<CodeBlocks>
  <CodeBlock maxLines={0} title="Python">
    ```python
    from hume import AsyncHumeClient
    from hume.expression_measurement.stream.stream.types import Config

    client = AsyncHumeClient(api_key="<YOUR_API_KEY>")
    async with client.expression_measurement.stream.connect(
        options={"config": Config(prosody={})}
    ) as socket:
        result = await socket.send_file("audio.mp3")
    ```
  </CodeBlock>

  <CodeBlock maxLines={0} title="TypeScript">
    ```typescript
    import { HumeClient } from "hume";

    const client = new HumeClient({ apiKey: "<YOUR_API_KEY>" });
    const socket = client.expressionMeasurement.stream.connect({
        config: { prosody: {} },
    });
    ```
  </CodeBlock>

  <CodeBlock maxLines={0} title=".NET">
    ```csharp
    using Hume;
    using Hume.ExpressionMeasurement.Stream;

    var client = new HumeClient("<YOUR_API_KEY>");
    var socket = client.ExpressionMeasurement.Stream.CreateStreamApi();
    await socket.ConnectAsync();
    await socket.Send(new StreamModelsEndpointPayload
    {
        Models = new Config
        {
            Prosody = new Dictionary<string, object?>(),
        },
    });
    ```
  </CodeBlock>
</CodeBlocks>

## Example job configuration

<CodeBlocks>
  <CodeBlock maxLines={0} title="cURL">
    ```bash
    curl -X POST "https://api.hume.ai/v0/batch/jobs" \
      -H "X-Hume-Api-Key: <YOUR_API_KEY>" \
      -H "Content-Type: application/json" \
      -d '{
        "models": {
          "prosody": {
            "granularity": "sentence",
            "identify_speakers": true
          }
        },
        "urls": ["https://example.com/audio.mp3"]
      }'
    ```
  </CodeBlock>

  <CodeBlock maxLines={0} title="Python">
    ```python
    from hume import HumeClient
    from hume.expression_measurement.batch.types import Models, Prosody

    client = HumeClient(api_key="<YOUR_API_KEY>")
    job = client.expression_measurement.batch.start_inference_job(
        urls=["https://example.com/audio.mp3"],
        models=Models(
            prosody=Prosody(
                granularity="sentence",
                identify_speakers=True,
            )
        ),
    )
    ```
  </CodeBlock>

  <CodeBlock maxLines={0} title="TypeScript">
    ```typescript
    import { HumeClient } from "hume";

    const client = new HumeClient({ apiKey: "<YOUR_API_KEY>" });
    const job = await client.expressionMeasurement.batch.startInferenceJob({
        urls: ["https://example.com/audio.mp3"],
        models: {
            prosody: {
                granularity: "sentence",
                identifySpeakers: true,
            },
        },
    });
    ```
  </CodeBlock>

  <CodeBlock maxLines={0} title=".NET">
    ```csharp
    using Hume;
    using Hume.ExpressionMeasurement.Batch;

    var client = new HumeClient("<YOUR_API_KEY>");
    var job = await client.ExpressionMeasurement.Batch.StartInferenceJobAsync(
        new InferenceBaseRequest
        {
            Urls = ["https://example.com/audio.mp3"],
            Models = new Models
            {
                Prosody = new Prosody
                {
                    Granularity = Granularity.Sentence,
                    IdentifySpeakers = true,
                },
            },
        }
    );
    ```
  </CodeBlock>
</CodeBlocks>

<Callout intent="info">
  The example job configuration above applies to the Batch API. In the Streaming API, the prosody model uses default
  settings and does not accept job configuration parameters.
</Callout>

## Output

Each prediction includes:

* **Time interval**: the `begin` and `end` timestamps in seconds
* **Emotion scores**: scores for each of the 48 expressions

```json
{
  "grouped_predictions": [
    {
      "id": "unknown",
      "predictions": [
        {
          "text": "I'm so happy to see you",
          "time": {
            "begin": 0.32,
            "end": 1.84
          },
          "confidence": 0.95,
          "speaker_confidence": null,
          "emotions": [
            { "name": "Admiration", "score": 0.107 },
            { "name": "Joy", "score": 0.482 },
            ...
          ]
        }
      ]
    }
  ]
}
```

## Granularity

The `granularity` parameter controls how speech is segmented before predictions are generated. This parameter is only
available in the Batch API.

<table>
  <tbody>
    <tr>
      <th width="28%">
        Value
      </th>

      <th>
        Description
      </th>
    </tr>

    <tr>
      <td>
        `word`
      </td>

      <td>
        One prediction per transcribed word. Provides the most detailed temporal resolution.
      </td>
    </tr>

    <tr>
      <td>
        `sentence`
      </td>

      <td>
        One prediction per sentence, as determined by natural speech pauses and punctuation.
      </td>
    </tr>

    <tr>
      <td>
        `utterance`
      </td>

      <td>
        One prediction per utterance, a continuous segment of speech separated by pauses. This is the default.
      </td>
    </tr>

    <tr>
      <td>
        `conversational_turn`
      </td>

      <td>
        One prediction per speaker turn. Requires 

        `identify_speakers`

         to be enabled.
      </td>
    </tr>
  </tbody>
</table>

## Sliding window

The `window` parameter provides an alternative to granularity-based segmentation. Instead of splitting audio at natural
speech boundaries, it analyzes the audio in fixed-length, overlapping windows.

<CodeBlocks>
  <CodeBlock maxLines={0} title="cURL">
    ```bash
    curl -X POST "https://api.hume.ai/v0/batch/jobs" \
      -H "X-Hume-Api-Key: <YOUR_API_KEY>" \
      -H "Content-Type: application/json" \
      -d '{
        "models": {
          "prosody": {
            "window": {
              "length": 4.0,
              "step": 1.0
            }
          }
        },
        "urls": ["https://example.com/audio.mp3"]
      }'
    ```
  </CodeBlock>

  <CodeBlock maxLines={0} title="Python">
    ```python
    from hume import HumeClient
    from hume.expression_measurement.batch.types import Models, Prosody, Window

    client = HumeClient(api_key="<YOUR_API_KEY>")
    job = client.expression_measurement.batch.start_inference_job(
        urls=["https://example.com/audio.mp3"],
        models=Models(
            prosody=Prosody(
                window=Window(length=4.0, step=1.0)
            )
        ),
    )
    ```
  </CodeBlock>

  <CodeBlock maxLines={0} title="TypeScript">
    ```typescript
    import { HumeClient } from "hume";

    const client = new HumeClient({ apiKey: "<YOUR_API_KEY>" });
    const job = await client.expressionMeasurement.batch.startInferenceJob({
        urls: ["https://example.com/audio.mp3"],
        models: {
            prosody: {
                window: { length: 4.0, step: 1.0 },
            },
        },
    });
    ```
  </CodeBlock>

  <CodeBlock maxLines={0} title=".NET">
    ```csharp
    using Hume;
    using Hume.ExpressionMeasurement.Batch;

    var client = new HumeClient("<YOUR_API_KEY>");
    var job = await client.ExpressionMeasurement.Batch.StartInferenceJobAsync(
        new InferenceBaseRequest
        {
            Urls = ["https://example.com/audio.mp3"],
            Models = new Models
            {
                Prosody = new Prosody
                {
                    Window = new Window { Length = 4.0, Step = 1.0 },
                },
            },
        }
    );
    ```
  </CodeBlock>
</CodeBlocks>

* **`length`**: Duration of each window in seconds (minimum 0.5).
* **`step`**: How far to advance between windows in seconds (minimum 0.5). A step smaller than the length creates
  overlapping windows.

## Expressions

**The speech prosody model measures the following 48 expressions.** These are the same expressions measured by the
[facial expression](/docs/expression-measurement/models/face) and
[vocal burst](/docs/expression-measurement/models/vocal-burst) models.

|                        |                |               |                     |
| :--------------------- | :------------- | :------------ | :------------------ |
| Admiration             | Confusion      | Empathic Pain | Pride               |
| Adoration              | Contempt       | Entrancement  | Realization         |
| Aesthetic Appreciation | Contentment    | Envy          | Relief              |
| Amusement              | Craving        | Excitement    | Romance             |
| Anger                  | Desire         | Fear          | Sadness             |
| Anxiety                | Determination  | Guilt         | Satisfaction        |
| Awe                    | Disappointment | Horror        | Shame               |
| Awkwardness            | Disgust        | Interest      | Surprise (negative) |
| Boredom                | Distress       | Joy           | Surprise (positive) |
| Calmness               | Doubt          | Love          | Sympathy            |
| Concentration          | Ecstasy        | Nostalgia     | Tiredness           |
| Contemplation          | Embarrassment  | Pain          | Triumph             |

***