import math

import torch

from qrya_gpt.checkpoint import load_checkpoint, model_from_checkpoint, save_checkpoint
from qrya_gpt.config import get_config
from qrya_gpt.dataset import InstructData, encode_example
from qrya_gpt.formats import Example
from qrya_gpt.model import GPTModel
from qrya_gpt.tokenizer import BPETokenizer
from qrya_gpt.train import lr_at, make_optimizer, train_step

EX = Example("flashcard", "La médiane partage une série triée en deux moitiés.",
             [("<front>", "La médiane"), ("<back>", "La valeur qui partage la série en deux"),
              ("<exp>", "Le texte dit : la médiane partage la série.")])


def _setup():
    torch.manual_seed(0)
    tok = BPETokenizer.train([EX.context, " ".join(t for _, t in EX.fields)] * 3, vocab_size=300)
    model = GPTModel(get_config("test", vocab_size=tok.vocab_size, context_length=96))
    return tok, model


def test_loss_mask_only_on_target():
    tok, _ = _setup()
    x, y = encode_example(tok, EX, 96)
    assert len(x) == len(y)
    n_prompt = 3 + len(tok.encode(EX.context))
    assert all(v == -100 for v in y[:n_prompt - 1])
    assert all(v != -100 for v in y[n_prompt - 1:])
    assert y[-1] == tok.eos_id


def test_overfit_minibatch_loss_decreases():
    tok, model = _setup()
    data = InstructData(tok, [EX] * 4, 96)
    xb, yb = data.batch([0, 1, 2, 3])
    opt = make_optimizer(model, lr=3e-3, weight_decay=0.0)
    model.train()
    first, _ = train_step(model, opt, xb, yb, grad_clip=1.0)
    for _ in range(60):
        last, _ = train_step(model, opt, xb, yb, grad_clip=1.0)
    assert last < first * 0.5, (first, last)


def test_lr_schedule_warmup_then_cosine():
    assert lr_at(0, 100, 10, 1e-3, 1e-4) < lr_at(9, 100, 10, 1e-3, 1e-4)
    assert math.isclose(lr_at(9, 100, 10, 1e-3, 1e-4), 1e-3)
    assert math.isclose(lr_at(100, 100, 10, 1e-3, 1e-4), 1e-4)


def test_checkpoint_save_reload_same_outputs(tmp_path):
    tok, model = _setup()
    model.eval()
    opt = make_optimizer(model, 1e-3, 0.1)
    p = tmp_path / "ck.pt"
    save_checkpoint(p, model, tok, step=7, stage="instruct", run_name="t", metrics={"val_loss": 1.0},
                    train_args={"stage": "instruct"}, optimizer=opt)
    payload = load_checkpoint(p)
    assert payload["step"] == 7 and payload["stage"] == "instruct" and payload["created_at"]
    m2, tok2 = model_from_checkpoint(payload)
    x = torch.randint(0, tok.vocab_size, (2, 12))
    assert torch.allclose(model(x), m2(x))
    assert tok2.encode(EX.context) == tok.encode(EX.context)
    assert payload["optimizer"] is not None
