import torch

from qrya_gpt.config import get_config
from qrya_gpt.model import GPTModel, LayerNorm


def _model(**kw):
    torch.manual_seed(0)
    m = GPTModel(get_config("test", **kw))
    m.eval()
    return m


def test_output_shape():
    m = _model()
    x = torch.randint(0, m.cfg.vocab_size, (3, 17))
    assert m(x).shape == (3, 17, m.cfg.vocab_size)


def test_causal_mask_no_future_leak():
    """Modifier les jetons futurs ne doit pas changer les logits des positions passées."""
    m = _model()
    x = torch.randint(0, m.cfg.vocab_size, (1, 20))
    y = x.clone()
    y[0, 10:] = (y[0, 10:] + 7) % m.cfg.vocab_size
    lx, ly = m(x), m(y)
    assert torch.allclose(lx[0, :10], ly[0, :10], atol=1e-5)
    assert not torch.allclose(lx[0, 10:], ly[0, 10:], atol=1e-5)


def test_attention_weights_are_causal_and_normalized():
    m = _model()
    att = m.trf_blocks[0].att
    x = torch.randn(2, 9, m.cfg.emb_dim)
    _, w = att(x, return_weights=True)
    assert torch.allclose(w.sum(-1), torch.ones_like(w.sum(-1)), atol=1e-5)
    upper = torch.triu(torch.ones(9, 9, dtype=torch.bool), diagonal=1)
    assert (w[..., upper] == 0).all()


def test_fused_and_explicit_attention_match():
    m = _model()
    x = torch.randint(0, m.cfg.vocab_size, (2, 15))
    fused = m(x)
    for blk in m.trf_blocks:
        blk.att.use_fused = False
    assert torch.allclose(fused, m(x), atol=1e-5)


def test_weight_tying_and_param_count():
    m = _model()
    assert m.out_head.weight.data_ptr() == m.tok_emb.weight.data_ptr()
    untied = GPTModel(get_config("test", tie_weights=False))
    assert untied.num_parameters() - m.num_parameters() == m.cfg.vocab_size * m.cfg.emb_dim


def test_layernorm_mean_zero_var_one():
    ln = LayerNorm(6)
    out = ln(torch.randn(4, 6) * 5 + 3)
    assert torch.allclose(out.mean(-1), torch.zeros(4), atol=1e-5)
    assert torch.allclose(out.var(-1, unbiased=False), torch.ones(4), atol=1e-3)


def test_too_long_sequence_rejected():
    m = _model()
    import pytest

    with pytest.raises(ValueError):
        m(torch.zeros(1, m.cfg.context_length + 1, dtype=torch.long))
