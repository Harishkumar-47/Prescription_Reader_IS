import pytest

from scripts.train_medicine_ocr import aligned_token_loss


def test_targets_are_not_shifted_twice_and_padding_does_not_change_loss():
    torch=pytest.importorskip("torch")
    labels=torch.tensor([[0,4,5,2,-100]])
    logits=torch.full((1,5,8),-10.0,requires_grad=True)
    with torch.no_grad():
        for position,token in enumerate(labels[0,:4]):
            logits[0,position,token]=10
    loss=aligned_token_loss(logits,labels)
    wrong=torch.nn.functional.cross_entropy(logits[:,:-1].reshape(-1,8),labels[:,1:].reshape(-1))
    assert loss.item()<1e-5
    assert wrong.item()>10
    loss.backward()
    assert logits.grad[0,-1].abs().sum()==0
    assert torch.isfinite(logits.grad).all()
    assert torch.allclose(aligned_token_loss(logits,labels,num_items_in_batch=4),loss)
    with pytest.raises(ValueError,match="positive"):
        aligned_token_loss(logits,labels,num_items_in_batch=0)
    with pytest.raises(ValueError,match="positions"):
        aligned_token_loss(logits[:,:3],labels)


def test_real_encoder_decoder_forward_uses_aligned_loss_and_backpropagates(request):
    torch=pytest.importorskip("torch")
    threads=torch.get_num_threads()
    torch.set_num_threads(1)
    request.addfinalizer(lambda: torch.set_num_threads(threads))
    transformers=pytest.importorskip("transformers")
    torch.manual_seed(42)
    encoder=transformers.ViTModel(transformers.ViTConfig(
        image_size=32,patch_size=16,hidden_size=32,num_hidden_layers=1,num_attention_heads=2,intermediate_size=64))
    decoder=transformers.TrOCRForCausalLM(transformers.TrOCRConfig(
        vocab_size=17,d_model=32,decoder_layers=1,decoder_attention_heads=2,decoder_ffn_dim=64,
        cross_attention_hidden_size=32,max_position_embeddings=32))
    model=transformers.VisionEncoderDecoderModel(encoder=encoder,decoder=decoder)
    model.config.decoder_start_token_id=0
    model.config.pad_token_id=1
    model.loss_function=aligned_token_loss
    labels=torch.tensor([[0,4,5,2],[0,6,2,-100]])
    output=model(pixel_values=torch.randn(2,3,32,32),labels=labels,use_cache=False)
    expected=torch.nn.functional.cross_entropy(output.logits.reshape(-1,17),labels.reshape(-1),ignore_index=-100)
    assert torch.allclose(output.loss,expected,atol=1e-6)
    output.loss.backward()
    assert any(p.grad is not None and p.grad.abs().sum()>0 for p in model.encoder.parameters())
    assert any(p.grad is not None and p.grad.abs().sum()>0 for p in model.decoder.parameters())


def test_probe_uses_distinct_training_labels_only():
    from scripts.probe_ocr_training import select_probe_rows
    rows=[{"split":"train","source":"a","text":text} for text in ["Aceta","aceta","Atrizin"]]
    assert len(select_probe_rows(rows))==2
    with pytest.raises(ValueError,match="training"):
        select_probe_rows(rows+[{"split":"validation","source":"a","text":"Napa"}])
    with pytest.raises(ValueError,match="distinct"):
        select_probe_rows(rows[:2])
