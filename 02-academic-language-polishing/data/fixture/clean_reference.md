# Compressed encoders for domain text --- fixture draft

[[P1]]
Compression lets a single encoder serve many deployment targets, yet published comparisons rarely hold the parameter budget fixed.
Most systems pair a transformer encoder with a task-specific head and fine-tune the whole stack.
In our setting memory, not latency, is the binding constraint during inference.
A convolutional neural network (CNN) trained on domain text already captures most of the lexical regularities we need.
Many published pipelines reuse such encoders as frozen feature extractors, and our baseline follows the same recipe.

[[P2]]
Large language model (LLM) benchmarks report comparable accuracy at a fraction of the quadratic cost.
We ask whether a small encoder matches a larger one once both are compressed to the same budget.
Block-sparse and low-rank approximations differ mainly in which tokens they keep exact.
Earlier convolutional neural network encoders were replaced once attention removed the recurrence bottleneck.
These encoders also serve as frozen feature extractors in most retrieval pipelines we review.

[[P3]]
We collected 480 labeled abstracts from three public corpora between 2019 and 2023 to build a balanced evaluation set.
We truncated every document to 4,096 tokens with a byte-pair tokenizer trained on the same corpus and dropped abstracts whose reference lists were incomplete.
We fine-tuned a 6-layer encoder with a hidden size of 768 for 12 epochs.
All runs ran on a single GPU and were repeated three times with different seeds.
We observed a consistent gain of 2.1 accuracy points over the recurrent baseline.

[[P4]]
Many prior systems require a separate reranker, whereas our encoder scores passages directly.
The out-of-domain drop is small because the two corpora share the same annotation guide.
The ablation indicates that sparsity, rather than depth, drives the gain.
The results show a consistent gain of 2.1 accuracy points over the recurrent baseline.
We list all hyperparameters in the appendix and release the code with the paper.

[[P5]]
We evaluated only English abstracts, so the tokenizer behaviour on morphologically rich languages remains untested.
The annotation budget allowed two passes over each document, and disagreements were resolved by a third annotator.
Because the test set was small, the confidence intervals were wide.
We therefore reported the intervals as descriptive rather than inferential.
