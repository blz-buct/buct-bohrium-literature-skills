# Compressed encoders for domain text --- fixture draft

[[P1]]
As is well known, pretrained encoders have become the default backbone for text classification.
Most systems pair a transformer encoder with a task-specific head and fine-tune the whole stack.
Compression therefore plays a critical role in deployment, where memory rather than latency is the binding constraint.
A convolutional neural network (CNN) trained on domain text already captures most of the lexical regularities we need.
A large number of systems rely on pretrained embeddings, and the baseline in this paper is one of them.

[[P2]]
We study whether a small encoder can match a larger one once both are compressed to the same budget.
A recent LLM benchmark reports comparable accuracy at a fraction of the quadratic cost.
It is worth noting that block-sparse and low-rank approximations differ mainly in which tokens they keep exact.
Earlier ConvNet encoders were replaced once attention removed the recurrence bottleneck.
Large language model (LLM) benchmarks also rely on these encoders as frozen feature extractors.

[[P3]]
We collected 480 labeled abstracts from three public corpora between 2019 and 2023 in order to build a balanced evaluation set.
We truncated every document to 4,096 tokens with a byte-pair tokenizer trained on the same corpus, dropped abstracts whose reference lists were incomplete, and kept the original train, development, and test splits so that the evaluation remains comparable with earlier work on this benchmark.
We fine-tuned a 6-layer encoder with a hidden size of 768 for 12 epochs.
All runs were executed on a single GPU and were repeated three times with different seeds.
We observed a consistent gain of 2.1 accuracy points over the recurrent baseline.

[[P4]]
A lot of prior systems require a separate reranker, whereas our encoder scores passages directly.
The out-of-domain drop is small due to the fact that the two corpora share the same annotation guide.
The ablation proves that sparsity, rather than depth, drives the gain.
The results shows a consistent gain of 2.1 accuracy points over the recurrent baseline.
We list all hyperparameters in appendix and release the code with the paper.

[[P5]]
We evaluated only English abstracts , so the tokenizer behaviour on morphologically rich languages remains untested.
The annotation budget allows two passes over each document, and disagreements were resolved by a third annotator.
Because the test set was small，the confidence intervals were wide.
We therefore  reported the intervals as descriptive rather than inferential.
