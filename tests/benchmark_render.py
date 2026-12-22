"""Measure median warm viewport layout time with python -m tests.benchmark_render."""

from statistics import median
from time import perf_counter

from charla.conversation import Conversation


def measure(count: int, *, streaming: bool) -> float:
    messages = [
        {'role': 'assistant' if i % 2 else 'user', 'text': f'Message {i}. ' + 'Some **styled** text. ' * 6}
        for i in range(count)
    ]
    pane = Conversation(messages)
    pane.streaming = streaming
    pane.follow = True
    pane.create_content(80, 24)
    samples = []
    for _ in range(15):
        if streaming:
            messages[-1]['text'] += ' chunk'
        start = perf_counter()
        pane.create_content(80, 24)
        samples.append(perf_counter() - start)
    return median(samples) * 1000


if __name__ == '__main__':
    for size in (10, 500):
        for live in (False, True):
            print(f'{size} messages, streaming={live}: {measure(size, streaming=live):.3f} ms/frame')
