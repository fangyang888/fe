# JavaScript 系统学习手册

> 从基础语法到高级前端工程实践 · 中文自学版

## 阅读说明

本手册以现代 JavaScript 为主。每章包含概念、代码、易错点、拓展实验和问题解答。纯语言示例可使用 Node.js 22 或现代浏览器；DOM、Storage 等示例请在浏览器中执行；标注 .mjs 的示例作为独立模块运行。各代码块独立执行，避免变量重复声明。部分代码为教学片段，不应未经测试直接用于生产。

## 目录


**第一篇 · 语言基础**

- [第 1 章 JavaScript 运行环境](#chapter-01)
- [第 2 章 变量与声明](#chapter-02)
- [第 3 章 基本类型与 typeof](#chapter-03)
- [第 4 章 数字精度](#chapter-04)
- [第 5 章 类型转换与相等](#chapter-05)
- [第 6 章 运算符与短路](#chapter-06)
- [第 7 章 字符串与 Unicode](#chapter-07)
- [第 8 章 条件与循环](#chapter-08)
- [第 9 章 函数与参数](#chapter-09)
- [第 10 章 数组基础](#chapter-10)
- [第 11 章 数组高阶方法](#chapter-11)
- [第 12 章 对象与解构](#chapter-12)
- [第 13 章 Map 与 Set](#chapter-13)

**第二篇 · 核心原理**

- [第 14 章 作用域与闭包](#chapter-14)
- [第 15 章 this 与调用方式](#chapter-15)
- [第 16 章 原型链](#chapter-16)
- [第 17 章 class 与继承](#chapter-17)
- [第 18 章 属性描述符与 Proxy](#chapter-18)
- [第 19 章 错误处理](#chapter-19)

**第三篇 · 异步与模块**

- [第 20 章 Promise 基础](#chapter-20)
- [第 21 章 async 与 await](#chapter-21)
- [第 22 章 事件循环](#chapter-22)
- [第 23 章 Promise 组合与取消](#chapter-23)
- [第 24 章 模块化 ESM](#chapter-24)
- [第 25 章 迭代器与 Generator](#chapter-25)

**第四篇 · 浏览器开发**

- [第 26 章 DOM 查询与更新](#chapter-26)
- [第 27 章 DOM 事件与委托](#chapter-27)
- [第 28 章 Fetch 与 HTTP](#chapter-28)
- [第 29 章 存储与缓存](#chapter-29)

**第五篇 · 高级实战**

- [第 30 章 防抖与节流](#chapter-30)
- [第 31 章 并发任务池](#chapter-31)
- [第 32 章 深浅拷贝与不可变更新](#chapter-32)
- [第 33 章 内存管理](#chapter-33)
- [第 34 章 性能测量与主线程](#chapter-34)
- [第 35 章 Web Worker](#chapter-35)

**第六篇 · 工程与质量**

- [第 36 章 正则表达式](#chapter-36)
- [第 37 章 日期与国际化](#chapter-37)
- [第 38 章 Web 安全基础](#chapter-38)
- [第 39 章 测试与断言](#chapter-39)
- [第 40 章 Node.js 与文件操作](#chapter-40)
- [第 41 章 工程化与兼容性](#chapter-41)

- [综合实战](#projects)
- [API 速查与学习路线](#reference)


---

# 第一篇 · 语言基础

<a id="chapter-01"></a>

## 第 01 章 · JavaScript 运行环境

### 1. 核心知识

ECMAScript 定义语言本身，浏览器和 Node.js 提供不同的宿主 API。全局对象可以通过 globalThis 访问，但 DOM 不是语言标准的一部分。


![运行环境与语言边界](images/chapter-01.png)

### 2. 示例代码

```javascript
console.log(typeof globalThis);
console.log(typeof document);
console.log(typeof process);
```

### 3. 常见错误与边界

在 Node 中直接访问 document 会报错；在浏览器里也不应假定 process 存在。

### 4. 进阶理解

浏览器控制台执行表达式会显示求值结果，但脚本文件不会自动打印。使用 console.log 明确记录结果。Node 中可以将代码保存为 demo.mjs，再执行 node demo.mjs；浏览器可通过开发者工具控制台运行纯语言示例。

### 5. 动手实验：先预测，再运行

```javascript
const env = typeof document === 'undefined' ? '非 DOM 环境' : '浏览器';
console.log(env);
```

<details>
<summary>查看实验结果和解释</summary>

分别在 Node 和浏览器执行，观察输出；注意 Web Worker 同样没有 document。

</details>

### 6. 章节练习

**问题：** 如何写一个跨环境的 DOM 检测？

<details>
<summary>查看参考答案</summary>

typeof document !== 'undefined'，先判断再访问。

</details>


<a id="chapter-02"></a>

## 第 02 章 · 变量与声明

### 1. 核心知识

let 和 const 具有块级作用域及暂时性死区；var 具有函数作用域。const 禁止重新绑定，不会冻结对象内部属性。

### 2. 示例代码

```javascript
const user = { age: 18 };
user.age++;
if (true) { let x = 1; console.log(x); }
console.log(user.age);
```

### 3. 常见错误与边界

在声明之前访问 let 会产生 ReferenceError；不要把 const 理解为深度不可变。

### 4. 进阶理解

声明提升并不是把源代码搬到文件顶部。进入作用域时会创建绑定，但 let 与 const 必须等到声明语句执行后才初始化。循环中的 let 每次迭代可形成新的绑定，因此异步回调会捕获对应值。

### 5. 动手实验：先预测，再运行

```javascript
for (let i = 0; i < 3; i++) {
  setTimeout(() => console.log(i), 0);
}
```

<details>
<summary>查看实验结果和解释</summary>

输出 0、1、2。若换成 var，通常输出三次 3，因为回调共享同一个绑定。

</details>

### 6. 章节练习

**问题：** 如何禁止对象第一层属性被修改？

<details>
<summary>查看参考答案</summary>

Object.freeze(user)，但嵌套对象仍需单独处理。

</details>


<a id="chapter-03"></a>

## 第 03 章 · 基本类型与 typeof

### 1. 核心知识

七种原始类型为 undefined、null、boolean、number、bigint、string、symbol。其余为对象；函数是可调用对象。


![对象引用与重新绑定](images/chapter-03.png)

### 2. 示例代码

```javascript
console.log(typeof null);
console.log(typeof 1n);
console.log(typeof (() => {}));
console.log(Array.isArray([]));
```

### 3. 常见错误与边界

typeof null 为 object 是历史遗留；判断数组应使用 Array.isArray。

### 4. 进阶理解

变量保存的是值。对象赋值复制的是对象引用值，不意味着两个变量是同一个绑定。将参数重新赋值不会修改外层变量，但经由共享引用修改属性则会影响外部观察结果。

### 5. 动手实验：先预测，再运行

```javascript
let a = { n: 1 };
let b = a;
b.n = 2;
b = { n: 3 };
console.log(a.n, b.n);
```

<details>
<summary>查看实验结果和解释</summary>

输出 2、3；重新绑定 b 并不影响 a 所指向的对象。

</details>

### 6. 章节练习

**问题：** 如何区分 null 和普通对象？

<details>
<summary>查看参考答案</summary>

value === null；判断普通对象还需要更严格的原型约束。

</details>


<a id="chapter-04"></a>

## 第 04 章 · 数字精度

### 1. 核心知识

Number 使用 IEEE 754 双精度浮点数，十进制小数不一定精确。安全整数范围是 ±(2^53−1)。金额可使用整数最小单位，或采用十进制定点库。

### 2. 示例代码

```javascript
console.log(0.1 + 0.2);
console.log(Number.isSafeInteger(2 ** 53));
console.log((10 + 20) / 100);
console.log(9007199254740993n + 1n);
```

### 3. 常见错误与边界

不能直接混合 BigInt 和 Number 运算；JSON.stringify 默认不支持 BigInt。

### 4. 进阶理解

parseInt 读取合法前缀而非完整字符串；Number 要求整个字符串可转换。处理金额、页码等输入时应该先定义合法格式，再处理范围，避免把非法输入默默转换为默认值。

### 5. 动手实验：先预测，再运行

```javascript
console.log(parseInt('12px', 10));
console.log(Number('12px'));
console.log(Number.isNaN(NaN));
```

<details>
<summary>查看实验结果和解释</summary>

依次为 12、NaN、true。全局 isNaN 会先转换输入，与 Number.isNaN 不同。

</details>

### 6. 章节练习

**问题：** 如何比较两个计算得到的浮点数？

<details>
<summary>查看参考答案</summary>

按业务量级选择绝对或相对容差，而不是盲目使用 Number.EPSILON。

</details>


<a id="chapter-05"></a>

## 第 05 章 · 类型转换与相等

### 1. 核心知识

严格相等不进行隐式类型转换。Object.is 能区分正负零且认为 NaN 等于自身；数组 includes 使用 SameValueZero。

### 2. 示例代码

```javascript
console.log('1' == 1, '1' === 1);
console.log(Object.is(NaN, NaN));
console.log([NaN].includes(NaN));
console.log(Boolean('false'));
```

### 3. 常见错误与边界

空字符串和空白字符串转 Number 得到 0；字符串 false 本身是真值。

### 4. 进阶理解

抽象相等有复杂的转换规则。例如 null 与 undefined 在 == 下相等，但它们与 0 不相等。多数业务判断使用 === 更容易推断；只有明确需要兼容空值时才考虑刻意使用 value == null。

### 5. 动手实验：先预测，再运行

```javascript
console.log(null == undefined);
console.log(null == 0);
console.log(Object.is(-0, 0));
```

<details>
<summary>查看实验结果和解释</summary>

输出 true、false、false。

</details>

### 6. 章节练习

**问题：** 怎样判断输入不是有效数字？

<details>
<summary>查看参考答案</summary>

先验证非空及格式，再 Number 转换并用 Number.isFinite 检查。

</details>


<a id="chapter-06"></a>

## 第 06 章 · 运算符与短路

### 1. 核心知识

&& 和 || 返回操作数而不是强制返回布尔值。?? 只对 null 和 undefined 使用默认值；可选链在空值处短路。

### 2. 示例代码

```javascript
const config = { count: 0 };
console.log(config.count || 10);
console.log(config.count ?? 10);
console.log(config.user?.name);
```

### 3. 常见错误与边界

使用 || 设置默认值会覆盖合法的 0、false 和空字符串。

### 4. 进阶理解

可选链只保护连续的可选访问链，不能保护未声明的变量。使用 ?. 调用方法时仍需要确保存在的属性是可调用函数。对于需要明确错误的关键配置，过度使用可选链会隐藏数据契约问题。

### 5. 动手实验：先预测，再运行

```javascript
const data = { user: null };
console.log(data.user?.name ?? '匿名');
console.log(false ?? true);
```

<details>
<summary>查看实验结果和解释</summary>

输出匿名、false。将 data.user?.name 换成 data.user.name 会报错。

</details>

### 6. 章节练习

**问题：** 配置项允许 false 时如何设置默认值？

<details>
<summary>查看参考答案</summary>

使用 config.enabled ?? true。

</details>


<a id="chapter-07"></a>

## 第 07 章 · 字符串与 Unicode

### 1. 核心知识

字符串不可变。length 统计 UTF-16 代码单元，不等于用户感知字符数。for...of 按 Unicode 码点迭代，组合字符和 emoji 序列仍需分词。

### 2. 示例代码

```javascript
const s = '😀a';
console.log(s.length, [...s].length);
console.log(s.includes('a'));
console.log(`你好 ${s}`);
```

### 3. 常见错误与边界

直接 slice 可能切断代理对；用户昵称长度应明确按码点还是字素簇统计。

### 4. 进阶理解

字符串搜索和替换的输入参数可能是普通字符串或正则表达式。replace 接收字符串时仅替换首个匹配；replaceAll 可替换全部。split 适合分隔符明确的简单格式，复杂 CSV 不能直接按逗号切割。

### 5. 动手实验：先预测，再运行

```javascript
console.log('a,a,a'.replace('a','b'));
console.log('a,a,a'.replaceAll('a','b'));
```

<details>
<summary>查看实验结果和解释</summary>

输出 b,a,a 与 b,b,b；旧浏览器需要检查 replaceAll 支持情况。

</details>

### 6. 章节练习

**问题：** 如何按字素簇统计？

<details>
<summary>查看参考答案</summary>

支持的环境使用 Intl.Segmenter，granularity 为 grapheme。

</details>


<a id="chapter-08"></a>

## 第 08 章 · 条件与循环

### 1. 核心知识

for...of 适合可迭代对象，for...in 枚举可枚举字符串键（包含继承键）。循环中 break 退出，continue 跳过本轮。

### 2. 示例代码

```javascript
for (const n of [1,2,3,4]) {
  if (n % 2 === 0) continue;
  console.log(n);
}
for (const k of Object.keys({a:1,b:2})) console.log(k);
```

### 3. 常见错误与边界

不要用 for...in 遍历数组元素；它返回键且可能包含额外属性。

### 4. 进阶理解

循环的选型应体现意图：索引和邻居访问使用普通 for；遍历数组值使用 for...of；转换结果使用 map。嵌套循环可能使时间复杂度增长到 O(n²)，可以先构建索引以降低重复查找。

### 5. 动手实验：先预测，再运行

```javascript
const ids = new Set([2,4]);
console.log([1,2,3,4].filter(x => ids.has(x)));
```

<details>
<summary>查看实验结果和解释</summary>

得到 [2,4]。如果每次查找都遍历另一个大数组，通常会增加大量比较。

</details>

### 6. 章节练习

**问题：** 如何提前结束数组查找？

<details>
<summary>查看参考答案</summary>

使用 find、some 或 for...of 配合 break。

</details>


<a id="chapter-09"></a>

## 第 09 章 · 函数与参数

### 1. 核心知识

函数是值，可以作为参数和返回值。默认参数仅在参数为 undefined 时生效；剩余参数把多余实参收集为数组。

### 2. 示例代码

```javascript
function sum(...nums) { return nums.reduce((a,b)=>a+b,0); }
function greet(name='访客') { return `你好，${name}`; }
console.log(sum(1,2,3), greet());
```

### 3. 常见错误与边界

箭头函数没有自己的 arguments、this 或构造能力。

### 4. 进阶理解

纯函数在相同输入下返回相同结果，并且没有可观察副作用。它更便于测试与缓存。业务中网络请求不可避免有副作用，通常把纯数据计算与 I/O 分成两个模块。

### 5. 动手实验：先预测，再运行

```javascript
const calcTotal = (items) => items.reduce((n,x)=>n+x.price*x.qty,0);
console.log(calcTotal([{price:12,qty:3}]));
```

<details>
<summary>查看实验结果和解释</summary>

输出 36；函数没有修改 items，也不依赖外部可变状态。

</details>

### 6. 章节练习

**问题：** 如何转发任意数量参数？

<details>
<summary>查看参考答案</summary>

使用 (...args) => fn(...args)，若需保留动态 this 则用普通函数及 apply。

</details>


<a id="chapter-10"></a>

## 第 10 章 · 数组基础

### 1. 核心知识

数组是带 length 的特殊对象。push、pop、splice、sort 会修改原数组，slice、map、filter 返回新数组。

### 2. 示例代码

```javascript
const a = [3,1,2];
const b = [...a].sort((x,y)=>x-y);
console.log(a,b);
console.log(a.slice(0,2));
```

### 3. 常见错误与边界

默认 sort 按字符串顺序比较；浅复制不会复制嵌套对象。

### 4. 进阶理解

稀疏数组具有缺失索引，与值为 undefined 的密集数组并不完全相同。map 会跳过空洞；Array.from 可构建密集数组。初始化二维数组时要注意每行必须是独立对象。

### 5. 动手实验：先预测，再运行

```javascript
const matrix = Array.from({length:2},()=>Array(3).fill(0));
matrix[0][0]=1;
console.log(matrix);
```

<details>
<summary>查看实验结果和解释</summary>

第二行不会改变。如果使用 Array(2).fill(Array(3).fill(0))，两行会共享引用。

</details>

### 6. 章节练习

**问题：** 怎样删除指定索引且保持原数组不变？

<details>
<summary>查看参考答案</summary>

a.filter((_,i)=>i!==index)，或由两段 slice 拼接。

</details>


<a id="chapter-11"></a>

## 第 11 章 · 数组高阶方法

### 1. 核心知识

map 做一对一映射，filter 做筛选，reduce 做累积，some/every 做布尔判断，find 返回首个匹配元素。

### 2. 示例代码

```javascript
const orders=[{price:10,paid:true},{price:20,paid:false}];
const total=orders.filter(o=>o.paid).reduce((s,o)=>s+o.price,0);
console.log(total);
```

### 3. 常见错误与边界

reduce 不提供初始值时空数组会报错；map 不适合只做副作用。

### 4. 进阶理解

高阶方法的回调不仅接收当前值，通常还接收索引和数组。直接传入一个多参数函数可能意外使用索引，例如 map(parseInt) 将索引当作进制。

### 5. 动手实验：先预测，再运行

```javascript
console.log(['10','10','10'].map(parseInt));
console.log(['10','10','10'].map(x=>parseInt(x,10)));
```

<details>
<summary>查看实验结果和解释</summary>

分别为 [10,NaN,2] 和 [10,10,10]。

</details>

### 6. 章节练习

**问题：** 如何按状态统计订单数量？

<details>
<summary>查看参考答案</summary>

reduce 中用状态作为键累加，初始值使用空对象或 Map。

</details>


<a id="chapter-12"></a>

## 第 12 章 · 对象与解构

### 1. 核心知识

对象属性键为字符串或 Symbol。解构可提取属性、重命名和设置默认值；对象展开是浅复制，只复制自有可枚举属性。

### 2. 示例代码

```javascript
const user={name:'Ada',profile:{age:20}};
const {name:label,profile:{age}}=user;
const next={...user,profile:{...user.profile,age:21}};
console.log(label,age,next);
```

### 3. 常见错误与边界

直接解构 undefined 或 null 会报错；默认值不处理 null。

### 4. 进阶理解

对象展开的覆盖规则是后面的同名属性覆盖前面的属性。合并表单默认值时，应先确定 undefined 是否表示主动清空；否则简单展开可能把默认值覆盖为 undefined。

### 5. 动手实验：先预测，再运行

```javascript
const defaults={page:1,size:20};
const opts={page:2};
console.log({...defaults,...opts});
```

<details>
<summary>查看实验结果和解释</summary>

得到 page 为 2、size 为 20 的对象。交换展开顺序则默认值覆盖 opts。

</details>

### 6. 章节练习

**问题：** 如何判断属性是对象自身拥有？

<details>
<summary>查看参考答案</summary>

Object.hasOwn(obj,key)，旧环境用 Object.prototype.hasOwnProperty.call。

</details>


<a id="chapter-13"></a>

## 第 13 章 · Map 与 Set

### 1. 核心知识

Map 支持任意值作为键并保留插入顺序。Set 存储唯一值。对象键按引用身份比较，适合缓存、索引、去重。

### 2. 示例代码

```javascript
const unique=[...new Set([1,1,2])];
const counts=new Map();
for(const x of ['a','b','a']) counts.set(x,(counts.get(x)??0)+1);
console.log(unique,[...counts]);
```

### 3. 常见错误与边界

两个结构相同的对象不是同一个 Map 键；Set 不会按对象内容去重。

### 4. 进阶理解

Map 删除后再次插入同一个键会改变其插入顺序，可以用来实现简易 LRU 缓存。注意 get 返回 undefined 无法区分缺失键与值为 undefined，使用 has 来判断存在性。

### 5. 动手实验：先预测，再运行

```javascript
const m=new Map([['a',1],['b',2]]);
const v=m.get('a');m.delete('a');m.set('a',v);
console.log([...m.keys()]);
```

<details>
<summary>查看实验结果和解释</summary>

输出 ['b','a']，最早插入的键现在是 b。

</details>

### 6. 章节练习

**问题：** 如何根据 id 去重对象数组？

<details>
<summary>查看参考答案</summary>

用 Map 将 id 映射到对象，再取 values；需明确保留首项还是末项。

</details>


---

# 第二篇 · 核心原理

<a id="chapter-14"></a>

## 第 14 章 · 作用域与闭包

### 1. 核心知识

词法作用域由函数定义位置决定。闭包允许函数访问其外层词法环境，即使外层函数已经返回。


![闭包的生命周期](images/chapter-14.png)

### 2. 示例代码

```javascript
function counter(){
  let n=0;
  return ()=>++n;
}
const a=counter(),b=counter();
console.log(a(),a(),b());
```

### 3. 常见错误与边界

闭包可能持有大型对象；持续注册的监听器需要清理。

### 4. 进阶理解

闭包还适合封装一次性初始化、私有状态及函数工厂。返回的内部函数能够读写外层变量，但不同调用创建的环境独立。要避免无意捕获整个组件或大量数据。

### 5. 动手实验：先预测，再运行

```javascript
function makeAdder(x){return y=>x+y;}
const add5=makeAdder(5);
console.log(add5(2),add5(10));
```

<details>
<summary>查看实验结果和解释</summary>

输出 7、15，x 被保存在对应的词法环境中。

</details>

### 6. 章节练习

**问题：** 两个计数器为什么互不影响？

<details>
<summary>查看参考答案</summary>

每次 counter 调用创建独立的词法环境。

</details>


<a id="chapter-15"></a>

## 第 15 章 · this 与调用方式

### 1. 核心知识

普通函数的 this 主要由调用方式决定；箭头函数捕获外层 this。call/apply 显式调用，bind 创建绑定函数。

### 2. 示例代码

```javascript
const obj={x:7,get(){return this.x;}};
const fn=obj.get.bind(obj);
console.log(obj.get(),fn());
console.log(obj.get.call({x:9}));
```

### 3. 常见错误与边界

把对象方法直接交给回调会丢失接收者；严格模式下独立调用的 this 通常为 undefined。

### 4. 进阶理解

方法调用里的接收者由引用表达式决定，而不是函数曾经存在哪个对象中。把函数赋值给另一个对象再调用，this 就可以改变。箭头函数则不遵循该动态规则。

### 5. 动手实验：先预测，再运行

```javascript
const first={n:1,f(){return this.n;}};
const second={n:2,f:first.f};
console.log(second.f());
```

<details>
<summary>查看实验结果和解释</summary>

输出 2。若 first.f 已经 bind(first)，则调用绑定函数仍返回 1。

</details>

### 6. 章节练习

**问题：** 如何让事件回调保留实例 this？

<details>
<summary>查看参考答案</summary>

绑定一次 bind，或用箭头包装；移除监听器时使用同一函数引用。

</details>


<a id="chapter-16"></a>

## 第 16 章 · 原型链

### 1. 核心知识

对象可通过内部原型链接继承属性。读取属性先查自身，再沿原型链查找；构造函数的 prototype 与实例的原型相关。


![原型链属性查找](images/chapter-16.png)

### 2. 示例代码

```javascript
const base={say(){return 'hello';}};
const child=Object.create(base);
child.name='A';
console.log(child.say(),Object.getPrototypeOf(child)===base);
```

### 3. 常见错误与边界

不要混淆函数的 prototype 属性和对象的内部原型；避免修改内置原型。

### 4. 进阶理解

instanceof 通常检测构造器 prototype 是否出现在实例的原型链上，可能受 Symbol.hasInstance 和跨 realm 影响。判断数组时 Array.isArray 更稳妥。

### 5. 动手实验：先预测，再运行

```javascript
function Person(name){this.name=name;}
Person.prototype.say=function(){return this.name;};
const p=new Person('Lee');
console.log(p instanceof Person,p.say());
```

<details>
<summary>查看实验结果和解释</summary>

输出 true、Lee。say 由实例共享，并非每个实例复制一份。

</details>

### 6. 章节练习

**问题：** 如何创建无原型字典？

<details>
<summary>查看参考答案</summary>

Object.create(null)，或直接使用 Map。

</details>


<a id="chapter-17"></a>

## 第 17 章 · class 与继承

### 1. 核心知识

class 是基于原型的类语法，方法通常位于 prototype。派生构造函数必须在访问 this 前调用 super。私有字段使用 # 声明。

### 2. 示例代码

```javascript
class Counter {
  #n=0;
  inc(){return ++this.#n;}
}
class StepCounter extends Counter { twice(){return [this.inc(),this.inc()];} }
console.log(new StepCounter().twice());
```

### 3. 常见错误与边界

私有字段不等同于普通属性；旧 WebView 可能无法解析该语法。

### 4. 进阶理解

类字段中定义的箭头函数是实例自身的属性，通常每个实例拥有一份函数；原型方法可以共享。需要作为回调传递并保持 this 时可使用箭头字段，也可以显式绑定原型方法。

### 5. 动手实验：先预测，再运行

```javascript
class A { method(){} field=()=>{} }
const a=new A(),b=new A();
console.log(a.method===b.method,a.field===b.field);
```

<details>
<summary>查看实验结果和解释</summary>

输出 true、false。

</details>

### 6. 章节练习

**问题：** 继承和组合如何取舍？

<details>
<summary>查看参考答案</summary>

共享稳定的 is-a 契约可继承；灵活替换能力通常优先组合。

</details>


<a id="chapter-18"></a>

## 第 18 章 · 属性描述符与 Proxy

### 1. 核心知识

属性描述符控制可写、可枚举、可配置等行为。Proxy 拦截对象操作，Reflect 提供与内部操作对应的 API。

### 2. 示例代码

```javascript
const target={count:1};
const proxy=new Proxy(target,{set(t,k,v,r){
  if(k==='count' && v<0) throw new RangeError('negative');
  return Reflect.set(t,k,v,r);
}});
proxy.count=2;
console.log(target.count);
```

### 3. 常见错误与边界

Proxy 必须遵守目标对象的不变量；无法通过普通 polyfill 完整模拟。

### 4. 进阶理解

Object.defineProperty 在新建属性时，未显式提供的 writable、enumerable、configurable 默认是 false。访问器属性与数据属性不能在同一描述符中混用。

### 5. 动手实验：先预测，再运行

```javascript
const obj={};
Object.defineProperty(obj,'id',{value:1});
console.log(obj.id,Object.keys(obj));
```

<details>
<summary>查看实验结果和解释</summary>

输出 1 和空数组，因为 id 不可枚举。

</details>

### 6. 章节练习

**问题：** 为什么 set trap 返回布尔值？

<details>
<summary>查看参考答案</summary>

表示赋值是否成功，严格模式下 false 会导致 TypeError。

</details>


<a id="chapter-19"></a>

## 第 19 章 · 错误处理

### 1. 核心知识

throw 抛出异常，try/catch 捕获同步异常或被 await 的 Promise 拒绝，finally 用于清理。自定义错误应保留原因和上下文。

### 2. 示例代码

```javascript
function parse(text){
  try{return JSON.parse(text);}
  catch(e){throw new Error('无效 JSON',{cause:e});}
}
try{parse('{');}catch(e){console.log(e.message);}
```

### 3. 常见错误与边界

finally 中 return 会覆盖原返回值或异常；不要吞掉未知错误。

### 4. 进阶理解

异常应在能够做出决策的边界捕获。例如 API 层标注 HTTP 状态，业务层判断是否展示重试，UI 层输出友好的错误。避免每一层都打印同一堆栈造成重复日志。

### 5. 动手实验：先预测，再运行

```javascript
function divide(a,b){if(b===0)throw new RangeError('division by zero');return a/b;}
try{divide(1,0);}catch(e){console.log(e instanceof RangeError);}
```

<details>
<summary>查看实验结果和解释</summary>

输出 true；错误类型比对错误文案更可靠。

</details>

### 6. 章节练习

**问题：** 如何处理可恢复错误？

<details>
<summary>查看参考答案</summary>

只捕获预期类型，执行降级或重试；未知错误继续抛出。

</details>


---

# 第三篇 · 异步与模块

<a id="chapter-20"></a>

## 第 20 章 · Promise 基础

### 1. 核心知识

Promise 表示最终完成或失败的结果。then 返回新 Promise；回调返回值成为下一环节结果，抛错会导致拒绝。


![Promise 状态转换](images/chapter-20.png)

### 2. 示例代码

```javascript
Promise.resolve(2)
  .then(x=>x*3)
  .then(x=>{console.log(x);return x;})
  .catch(console.error);
```

### 3. 常见错误与边界

忘记 return 内部 Promise 会使后续链条提前执行；executor 是同步执行的。

### 4. 进阶理解

then 返回的 Promise 与原 Promise 是不同对象；每一环都可以恢复异常或传播异常。catch 返回正常值时，后续链会转入成功分支。

### 5. 动手实验：先预测，再运行

```javascript
Promise.reject(new Error('oops'))
 .catch(()=>0)
 .then(x=>console.log(x+1));
```

<details>
<summary>查看实验结果和解释</summary>

输出 1；如果 catch 重新抛错，则后续成功回调不会运行。

</details>

### 6. 章节练习

**问题：** Promise 能否改变已完成的状态？

<details>
<summary>查看参考答案</summary>

不能，一旦 fulfilled 或 rejected 就不可再次变更。

</details>


<a id="chapter-21"></a>

## 第 21 章 · async 与 await

### 1. 核心知识

async 函数始终返回 Promise，await 暂停当前异步函数的后续执行而非阻塞整个线程。独立任务可先启动再等待。

### 2. 示例代码

```javascript
async function main(){
 const a=Promise.resolve(1);
 const b=Promise.resolve(2);
 const result=await Promise.all([a,b]);
 console.log(result);
}
main().catch(console.error);
```

### 3. 常见错误与边界

连续 await 会串行等待；forEach 不会等待 async 回调完成。

### 4. 进阶理解

await 后的代码会异步继续，即使等待的是普通值。异步函数在执行到第一个 await 之前仍是同步执行的；调用方不等待返回值时，异常要通过 Promise 链处理。

### 5. 动手实验：先预测，再运行

```javascript
async function f(){console.log(1);await 0;console.log(2);}
console.log(3);f();console.log(4);
```

<details>
<summary>查看实验结果和解释</summary>

输出 3、1、4、2。

</details>

### 6. 章节练习

**问题：** 如何顺序执行任务？

<details>
<summary>查看参考答案</summary>

for...of 内使用 await；并发执行使用 Promise.all 加必要的限流。

</details>


<a id="chapter-22"></a>

## 第 22 章 · 事件循环

### 1. 核心知识

同步代码先运行，Promise reaction 和 queueMicrotask 进入微任务队列；浏览器通常在任务结束后清空微任务，再择机渲染及处理下一任务。


![浏览器事件循环](images/chapter-22.png)

### 2. 示例代码

```javascript
console.log('A');
setTimeout(()=>console.log('B'),0);
Promise.resolve().then(()=>console.log('C'));
console.log('D');
```

### 3. 常见错误与边界

setTimeout 0 不代表立即执行；大量递归微任务可能阻塞渲染。

### 4. 进阶理解

微任务也可以在运行中安排新的微任务，通常本次检查点会继续清空队列。定时器回调到达最短等待时间后只是具备运行条件，实际执行还受任务队列和页面状态影响。

### 5. 动手实验：先预测，再运行

```javascript
queueMicrotask(()=>{console.log('m1');queueMicrotask(()=>console.log('m3'));});
queueMicrotask(()=>console.log('m2'));
setTimeout(()=>console.log('t'),0);
```

<details>
<summary>查看实验结果和解释</summary>

输出 m1、m2、m3、t。

</details>

### 6. 章节练习

**问题：** 输出顺序是什么？

<details>
<summary>查看参考答案</summary>

A、D、C、B；Node 特有队列与阶段还需单独分析。

</details>


<a id="chapter-23"></a>

## 第 23 章 · Promise 组合与取消

### 1. 核心知识

all 任一拒绝即拒绝，allSettled 等待全部结算，race 取首个结算，any 取首个成功。AbortController 可通知支持 signal 的操作取消。

### 2. 示例代码

```javascript
async function main(){
 const r=await Promise.allSettled([Promise.resolve(1),Promise.reject('x')]);
 console.log(r);
 const c=new AbortController();
 c.abort();console.log(c.signal.aborted);
}
main();
```

### 3. 常见错误与边界

Promise.race 超时不会自动取消败者；all 失败也不会终止其他请求。

### 4. 进阶理解

Promise.all 按输入位置返回结果，不按完成时间排序。使用 allSettled 时每项保留成功值或失败原因，适合批量请求中允许部分失败的场景。

### 5. 动手实验：先预测，再运行

```javascript
const delay=(v,t)=>new Promise(r=>setTimeout(()=>r(v),t));
Promise.all([delay('slow',30),delay('fast',1)]).then(console.log);
```

<details>
<summary>查看实验结果和解释</summary>

输出 ['slow','fast']，尽管 fast 更早完成。

</details>

### 6. 章节练习

**问题：** 如何获取部分成功结果？

<details>
<summary>查看参考答案</summary>

allSettled 后按 status === 'fulfilled' 筛选，并单独处理失败原因。

</details>


<a id="chapter-24"></a>

## 第 24 章 · 模块化 ESM

### 1. 核心知识

ESM 使用 import/export 描述模块依赖，导入绑定是只读的实时绑定。浏览器需要 module script；Node 根据扩展名及 package.json 判定模块类型。

### 2. 示例代码

```javascript
// math.mjs
export const add=(a,b)=>a+b;
// app.mjs
// import {add} from './math.mjs';
console.log(add(1,2));
```

### 3. 常见错误与边界

循环依赖可能在初始化前访问绑定；动态 import 返回 Promise。

### 4. 进阶理解

ESM 的静态导入便于构建工具分析依赖；tree shaking 能否删除未使用代码也取决于模块副作用和构建配置。模块顶层通常使用严格模式，顶层 this 为 undefined。

### 5. 动手实验：先预测，再运行

```javascript
// demo.mjs
export let count=0;
export function inc(){count++;}
inc();console.log(count);
```

<details>
<summary>查看实验结果和解释</summary>

输出 1；另一个模块导入 count 后观察到的是实时绑定，不是初始值的副本。

</details>

### 6. 章节练习

**问题：** 如何按需加载模块？

<details>
<summary>查看参考答案</summary>

const mod = await import('./feature.mjs')，随后调用对应导出。

</details>


<a id="chapter-25"></a>

## 第 25 章 · 迭代器与 Generator

### 1. 核心知识

可迭代对象实现 Symbol.iterator，迭代器 next 返回 value 和 done。generator 使用 yield 暂停并恢复执行。

### 2. 示例代码

```javascript
function* range(n){
 for(let i=0;i<n;i++) yield i;
}
console.log([...range(4)]);
const it=range(2);console.log(it.next());
```

### 3. 常见错误与边界

generator 实例通常只能向前消费一次；展开无限序列不会结束。

### 4. 进阶理解

迭代器不仅可用来遍历，还能将计算按需求推迟。generator 的 return 会结束迭代；for...of 提前退出时通常执行迭代器的清理逻辑。

### 5. 动手实验：先预测，再运行

```javascript
function* seq(){try{yield 1;yield 2;}finally{console.log('cleanup');}}
for(const n of seq()){console.log(n);break;}
```

<details>
<summary>查看实验结果和解释</summary>

输出 1、cleanup。

</details>

### 6. 章节练习

**问题：** 如何惰性读取大序列？

<details>
<summary>查看参考答案</summary>

使用 generator 配合 for...of，满足条件后 break，不一次展开全部。

</details>


---

# 第四篇 · 浏览器开发

<a id="chapter-26"></a>

## 第 26 章 · DOM 查询与更新

### 1. 核心知识

DOM 是浏览器提供的文档树接口。querySelector 返回第一个匹配节点，querySelectorAll 返回静态 NodeList。textContent 写纯文本。

### 2. 示例代码

```javascript
const el=document.createElement('div');
el.textContent='安全文本 <b>示例</b>';
document.body.append(el);
console.log(el.textContent);
```

### 3. 常见错误与边界

不可信内容不能直接赋值 innerHTML；频繁 DOM 更新可能触发布局或绘制开销。

### 4. 进阶理解

DOM 的读取和写入应合理组织。例如多次读取尺寸并立即写入样式可能迫使浏览器频繁同步布局；先读取再批量写入更容易避免这种交替。

### 5. 动手实验：先预测，再运行

```javascript
const nodes=[...document.querySelectorAll('p')];
const widths=nodes.map(n=>n.offsetWidth);
nodes.forEach((n,i)=>{n.style.minWidth=`${widths[i]}px`;});
```

<details>
<summary>查看实验结果和解释</summary>

该示例将尺寸读取与写入分成两个阶段；实际效果需通过性能面板验证。

</details>

### 6. 章节练习

**问题：** 如何批量插入节点？

<details>
<summary>查看参考答案</summary>

先用 DocumentFragment 收集节点，再一次 append 到目标容器。

</details>


<a id="chapter-27"></a>

## 第 27 章 · DOM 事件与委托

### 1. 核心知识

事件经过捕获、目标和冒泡阶段。事件委托在父容器监听，通过 target.closest 判断子元素；currentTarget 是当前监听节点。


![DOM 事件传播](images/chapter-27.png)

### 2. 示例代码

```javascript
const list=document.createElement('ul');
list.innerHTML='<li><button data-id="1">查看</button></li>';
list.addEventListener('click',e=>{
 const btn=e.target.closest('button[data-id]');
 if(btn && list.contains(btn)) console.log(btn.dataset.id);
});
document.body.append(list);
```

### 3. 常见错误与边界

不是所有事件都冒泡；stopPropagation 与 preventDefault 的作用不同。

### 4. 进阶理解

事件监听选项 capture、once、passive 分别控制阶段、自动移除及是否承诺不阻止默认行为。removeEventListener 要求相同类型、函数引用及 capture 值。

### 5. 动手实验：先预测，再运行

```javascript
const handler=()=>console.log('clicked');
document.addEventListener('click',handler,{once:true});
// document.removeEventListener('click',handler);
```

<details>
<summary>查看实验结果和解释</summary>

注册后第一次点击触发，随后自动移除；匿名函数不容易按引用手动移除。

</details>

### 6. 章节练习

**问题：** 动态新增按钮需要重新注册监听吗？

<details>
<summary>查看参考答案</summary>

冒泡事件使用父级委托时不需要，但需保证选择器和容器边界正确。

</details>


<a id="chapter-28"></a>

## 第 28 章 · Fetch 与 HTTP

### 1. 核心知识

fetch 在收到 HTTP 错误状态时通常仍会 resolve，需检查 response.ok。网络错误、取消和 HTTP 错误应分类处理。


![请求竞态控制](images/chapter-28.png)

### 2. 示例代码

```javascript
async function getJSON(url,signal){
 const res=await fetch(url,{signal});
 if(!res.ok) throw new Error(`HTTP ${res.status}`);
 return res.json();
}
// getJSON('/api/users').then(console.log).catch(console.error);
```

### 3. 常见错误与边界

跨域请求受 CORS 约束，前端不能靠随意设置请求头绕开服务端策略。

### 4. 进阶理解

服务端分页响应可能乱序返回，UI 应记录请求对应的搜索词或版本号。取消请求能减少浪费，但仍应检查结果是否属于当前状态，尤其是后处理也涉及异步步骤时。

### 5. 动手实验：先预测，再运行

```javascript
let version=0;
async function latest(task,commit){const id=++version;const value=await task();if(id===version)commit(value);}
latest(()=>new Promise(r=>setTimeout(()=>r('old'),30)),console.log);
latest(()=>Promise.resolve('new'),console.log);
```

<details>
<summary>查看实验结果和解释</summary>

只输出 new；较旧结果即使成功也不会提交。

</details>

### 6. 章节练习

**问题：** 怎样避免旧请求覆盖新结果？

<details>
<summary>查看参考答案</summary>

取消上一请求，并使用请求序号校验最新结果。

</details>


<a id="chapter-29"></a>

## 第 29 章 · 存储与缓存

### 1. 核心知识

localStorage 同步保存字符串，sessionStorage 按页面会话隔离，IndexedDB 适合异步结构化存储。缓存需明确版本、过期及失效策略。

### 2. 示例代码

```javascript
const key='demo:settings';
localStorage.setItem(key,JSON.stringify({theme:'dark'}));
const data=JSON.parse(localStorage.getItem(key)??'{}');
console.log(data);
localStorage.removeItem(key);
```

### 3. 常见错误与边界

存储可能受配额、安全策略或隐私模式限制；不能当作敏感信息保险箱。

### 4. 进阶理解

带 TTL 的缓存应把过期时间与数据一起存放。读取时先判断过期，再解码；持久化失败时可选择降级到内存缓存，但应允许调用方获知失败。

### 5. 动手实验：先预测，再运行

```javascript
const cache=new Map();
function put(k,v,ttl){cache.set(k,{v,expires:Date.now()+ttl});}
function get(k){const x=cache.get(k);if(!x||Date.now()>=x.expires){cache.delete(k);return undefined;}return x.v;}
put('a',1,1000);console.log(get('a'));
```

<details>
<summary>查看实验结果和解释</summary>

通常输出 1；过期后返回 undefined。正式缓存还应限制容量。

</details>

### 6. 章节练习

**问题：** 如何处理缓存结构升级？

<details>
<summary>查看参考答案</summary>

使用版本字段及迁移逻辑；无法迁移时仅清理对应业务键。

</details>


---

# 第五篇 · 高级实战

<a id="chapter-30"></a>

## 第 30 章 · 防抖与节流

### 1. 核心知识

防抖在一段安静期后执行，节流限制单位时间内的执行频率。搜索建议适合防抖，滚动采样适合节流或 requestAnimationFrame。

### 2. 示例代码

```javascript
function debounce(fn,ms){
 let timer;
 return function(...args){
  clearTimeout(timer);
  timer=setTimeout(()=>fn.apply(this,args),ms);
 };
}
const log=debounce(console.log,100);log(1);log(2);
```

### 3. 常见错误与边界

组件卸载时需要清理定时器；防抖不能替代网络请求取消。

### 4. 进阶理解

节流实现有前缘、后缘等多种语义。下面实现前缘节流，首次调用立即执行，窗口期内的调用丢弃。适用于不要求处理最后一次输入的采样场景。

### 5. 动手实验：先预测，再运行

```javascript
function throttle(fn,ms){let last=-Infinity;return function(...args){const now=performance.now();if(now-last>=ms){last=now;return fn.apply(this,args);}};}
const f=throttle(console.log,1000);f(1);f(2);
```

<details>
<summary>查看实验结果和解释</summary>

通常只输出 1。需要最后一次调用时应增加尾部调度及 cancel。

</details>

### 6. 章节练习

**问题：** 上述代码最终输出什么？

<details>
<summary>查看参考答案</summary>

通常只输出 2，因为第二次调用清除了第一次定时器。

</details>


<a id="chapter-31"></a>

## 第 31 章 · 并发任务池

### 1. 核心知识

任务池限制同时运行的异步任务数量，适用于上传、批量请求和后台作业。应明确结果顺序、失败策略与取消语义。


![并发池调度](images/chapter-31.png)

### 2. 示例代码

```javascript
async function pool(items,limit,work){
 if(!Number.isInteger(limit)||limit<1) throw new RangeError('limit');
 const out=[];let i=0;
 async function worker(){while(i<items.length){const k=i++;try{out[k]={ok:true,value:await work(items[k])};}catch(error){out[k]={ok:false,error};}}}
 await Promise.all(Array.from({length:Math.min(limit,items.length)},worker));return out;
}
pool([1,2,3],2,async x=>x*2).then(console.log);
```

### 3. 常见错误与边界

不要把已启动的 Promise 数组当作待调度任务；限制只能控制启动时机。

### 4. 进阶理解

并发限制和速率限制不同：前者约束同时在途数量，后者约束单位时间启动数量。处理接口限额时，通常还需要遵守服务端 Retry-After、退避和幂等性约束。

### 5. 动手实验：先预测，再运行

```javascript
async function retry(fn,max=3){for(let i=0;i<max;i++){try{return await fn();}catch(e){if(i===max-1)throw e;await new Promise(r=>setTimeout(r,100*2**i));}}}
let n=0;retry(()=>{if(++n<2)throw Error('temporary');return n;}).then(console.log);
```

<details>
<summary>查看实验结果和解释</summary>

输出 2；教学示例重试所有错误，生产应只重试明确可恢复且安全的操作，并验证 max。

</details>

### 6. 章节练习

**问题：** 为什么先记录索引再 await？

<details>
<summary>查看参考答案</summary>

保证每项只分配一次，且结果保留输入顺序。

</details>


<a id="chapter-32"></a>

## 第 32 章 · 深浅拷贝与不可变更新

### 1. 核心知识

浅拷贝共享嵌套引用；structuredClone 支持循环引用及多种内置类型，但不支持函数和 DOM 节点。状态更新可沿修改路径复制。

### 2. 示例代码

```javascript
const old={items:[{id:1,done:false}]};
const next={...old,items:old.items.map(x=>x.id===1?{...x,done:true}:x)};
console.log(old.items[0].done,next.items[0].done);
```

### 3. 常见错误与边界

JSON 序列化会丢失部分类型且不能处理循环引用；structuredClone 也不是任意对象的完整复制。

### 4. 进阶理解

structuredClone 支持 Map、Set、Date 等对象，并保留克隆图内的共享引用关系。但用户自定义类的原型及描述符通常不能完整保留。对业务模型复制应明确所需语义。

### 5. 动手实验：先预测，再运行

```javascript
const a={};a.self=a;
const b=structuredClone(a);
console.log(b!==a,b.self===b);
```

<details>
<summary>查看实验结果和解释</summary>

输出 true、true；JSON.stringify(a) 则因循环引用报错。

</details>

### 6. 章节练习

**问题：** 为何状态更新不必全量深拷贝？

<details>
<summary>查看参考答案</summary>

结构共享保留未修改节点引用，减少分配并支持浅比较。

</details>


<a id="chapter-33"></a>

## 第 33 章 · 内存管理

### 1. 核心知识

垃圾回收根据可达性回收对象。闭包、全局缓存、监听器和定时器可能延长引用生命周期。WeakMap 的键不会因 Map 本身而被强引用保留。


![垃圾回收与可达性](images/chapter-33.png)

### 2. 示例代码

```javascript
const metadata=new WeakMap();
let node={};
metadata.set(node,{created:Date.now()});
console.log(metadata.has(node));
node=null;
```

### 3. 常见错误与边界

垃圾回收时间不可预测；不能依赖它执行关键清理操作。

### 4. 进阶理解

内存泄漏排查可比较多次操作前后的堆快照，观察本应释放的对象是否仍被保留。仅看到内存增长不足以证明泄漏，因为缓存和垃圾回收策略也会导致波动。

### 5. 动手实验：先预测，再运行

```javascript
function start(){const id=setInterval(()=>{},1000);return ()=>clearInterval(id);}
const dispose=start();dispose();
```

<details>
<summary>查看实验结果和解释</summary>

dispose 停止定时器；资源生命周期通过显式接口表达，不依赖垃圾回收。

</details>

### 6. 章节练习

**问题：** 组件卸载要清理什么？

<details>
<summary>查看参考答案</summary>

定时器、订阅、事件监听、观察器、网络操作及外部资源。

</details>


<a id="chapter-34"></a>

## 第 34 章 · 性能测量与主线程

### 1. 核心知识

优化之前应测量。performance.now 提供单调时间，长任务可能影响交互。分批处理、Worker 和减少布局读取可降低主线程负担。

### 2. 示例代码

```javascript
const start=performance.now();
let total=0;for(let i=0;i<100000;i++) total+=i;
console.log(total,performance.now()-start);
```

### 3. 常见错误与边界

单次微基准容易受 JIT 和系统噪声影响；不要把耗时全部归因于 JS。

### 4. 进阶理解

长列表渲染通常采用虚拟列表，只渲染视口附近元素。它减少 DOM 数量，但不一定降低原始数据的内存占用。可变高度、滚动恢复、可访问性需要额外考虑。

### 5. 动手实验：先预测，再运行

```javascript
function visibleRange(scrollTop,height,rowHeight,count){return [Math.max(0,Math.floor(scrollTop/rowHeight)),Math.min(count,Math.ceil((scrollTop+height)/rowHeight))];}
console.log(visibleRange(120,200,40,100));
```

<details>
<summary>查看实验结果和解释</summary>

输出 [3,8]，表示渲染索引 3 到 7；真实组件通常增加 overscan。

</details>

### 6. 章节练习

**问题：** 大量纯计算如何避免卡住 UI？

<details>
<summary>查看参考答案</summary>

考虑 Worker；不能移到 Worker 的工作按时间预算分批执行。

</details>


<a id="chapter-35"></a>

## 第 35 章 · Web Worker

### 1. 核心知识

Worker 有独立执行环境，通过消息传递与主线程交互，不能直接操作 DOM。Transferable 可转移 ArrayBuffer 所有权。


![Worker 消息通信](images/chapter-35.png)

### 2. 示例代码

```javascript
// worker.js
self.onmessage=({data})=>self.postMessage(data.map(x=>x*2));
// main.js 中使用：
// const w=new Worker('./worker.js');
// w.onmessage=e=>console.log(e.data);
// w.postMessage([1,2]);
```

### 3. 常见错误与边界

消息复制有成本；Worker 不保证所有任务都更快。

### 4. 进阶理解

ArrayBuffer 转移可避免复制大型二进制数据，转移后发送方原缓冲区会分离。Worker 消息协议可用 id 区分请求与响应，并为错误、超时和销毁设计处理路径。

### 5. 动手实验：先预测，再运行

```javascript
const buffer=new ArrayBuffer(16);
const moved=structuredClone(buffer,{transfer:[buffer]});
console.log(buffer.byteLength,moved.byteLength);
```

<details>
<summary>查看实验结果和解释</summary>

输出 0、16；这是转移所有权的效果，而不是普通浅复制。

</details>

### 6. 章节练习

**问题：** 什么时候终止 Worker？

<details>
<summary>查看参考答案</summary>

任务不再需要、页面或组件销毁时 terminate，并拒绝尚未完成的业务请求。

</details>


---

# 第六篇 · 工程与质量

<a id="chapter-36"></a>

## 第 36 章 · 正则表达式

### 1. 核心知识

正则适合模式匹配而非任意复杂语法解析。捕获组、量词、字符类和标志决定匹配行为；g 和 y 会影响 lastIndex。

### 2. 示例代码

```javascript
const pattern=/^(?<year>\d{4})-(?<month>\d{2})-(?<day>\d{2})$/;
console.log(pattern.exec('2026-12-03')?.groups);
console.log('a  b'.replace(/\s+/g,' '));
```

### 3. 常见错误与边界

日期格式合法不代表日期真实存在；复杂嵌套量词可能导致灾难性回溯。

### 4. 进阶理解

正则的 g 标志适合查找全部匹配，但复用带 g 的正则执行 test 时会受到 lastIndex 影响。验证单个输入的布尔匹配一般不需要 g。

### 5. 动手实验：先预测，再运行

```javascript
const r=/a/g;
console.log(r.test('a'),r.test('a'));
console.log(/a/.test('a'),/a/.test('a'));
```

<details>
<summary>查看实验结果和解释</summary>

第一行 true、false，第二行 true、true。

</details>

### 6. 章节练习

**问题：** 如何验证月份范围？

<details>
<summary>查看参考答案</summary>

提取后转换数字判断 1 到 12，并独立验证日期或使用可靠日期库。

</details>


<a id="chapter-37"></a>

## 第 37 章 · 日期与国际化

### 1. 核心知识

Date 存储时间戳，时区影响展示和本地字段。Intl 提供区域化格式化。业务必须区分绝对时刻、日历日期和本地时间。

### 2. 示例代码

```javascript
const d=new Date('2026-12-03T00:00:00Z');
console.log(d.toISOString());
console.log(new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Singapore',dateStyle:'full',timeStyle:'short'}).format(d));
```

### 3. 常见错误与边界

不要依赖非标准日期字符串解析；日期加一天不总是加固定 24 小时。

### 4. 进阶理解

展示货币应将数值和币种分开保存，而不是解析已经格式化的字符串。Intl.NumberFormat 能依据区域和币种格式化，但不会进行汇率转换。

### 5. 动手实验：先预测，再运行

```javascript
const f=new Intl.NumberFormat('zh-CN',{style:'currency',currency:'CNY'});
console.log(f.format(1234.5));
```

<details>
<summary>查看实验结果和解释</summary>

得到按区域格式化的人民币金额；符号与空格可能随运行环境的区域数据变化。

</details>

### 6. 章节练习

**问题：** 服务器如何传输绝对时间？

<details>
<summary>查看参考答案</summary>

使用带 Z 或明确偏移量的 ISO 8601 字符串，或约定单位的 Unix 时间戳。

</details>


<a id="chapter-38"></a>

## 第 38 章 · Web 安全基础

### 1. 核心知识

XSS 来自不可信数据进入可执行上下文；CSRF 涉及浏览器自动携带凭证。应按上下文转义、采用安全 DOM API、服务端校验及合理 Cookie 策略。

### 2. 示例代码

```javascript
function renderName(name){
 const el=document.createElement('span');
 el.textContent=name;
 return el;
}
document.body.append(renderName('<img src=x>'));
```

### 3. 常见错误与边界

客户端校验不代替服务器权限校验；CORS 也不是通用授权机制。

### 4. 进阶理解

URL 也是不可信输入。使用 URL 解析后校验协议与允许的来源；不要只检查字符串前缀。应用内跳转和外链跳转应有不同信任策略。

### 5. 动手实验：先预测，再运行

```javascript
function allowed(raw){try{const u=new URL(raw,'https://example.com');return u.protocol==='https:'&&u.origin==='https://example.com';}catch{return false;}}
console.log(allowed('/help'),allowed('https://other.example/'));
```

<details>
<summary>查看实验结果和解释</summary>

输出 true、false；实际白名单应替换为项目允许的来源。

</details>

### 6. 章节练习

**问题：** 为何不能把用户输入直接放入 innerHTML？

<details>
<summary>查看参考答案</summary>

浏览器可能把输入解释为可执行标记；纯文本应使用 textContent。

</details>


<a id="chapter-39"></a>

## 第 39 章 · 测试与断言

### 1. 核心知识

单元测试验证独立行为，集成测试验证模块协作，端到端测试验证用户路径。测试应覆盖正常、边界及错误分支。

### 2. 示例代码

```javascript
// test.mjs: node --test test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
const clamp=(n,min,max)=>Math.min(max,Math.max(min,n));
test('clamp',()=>{assert.equal(clamp(12,0,10),10);assert.equal(clamp(-1,0,10),0);});
```

### 3. 常见错误与边界

仅覆盖正常路径无法证明健壮性；异步测试必须等待 Promise。

### 4. 进阶理解

测试可使用依赖注入替代真实网络、时间和随机数。如此能够构造稳定输入、重复执行错误分支，并避免测试依赖外部服务或真实账号。

### 5. 动手实验：先预测，再运行

```javascript
async function load(fetchUser){const u=await fetchUser();return u.name;}
load(async()=>({name:'mock'})).then(console.log);
```

<details>
<summary>查看实验结果和解释</summary>

输出 mock；正式测试使用断言并等待异步函数结束。

</details>

### 6. 章节练习

**问题：** 测试并发池需覆盖哪些边界？

<details>
<summary>查看参考答案</summary>

空输入、非法并发数、单任务失败、顺序保持和最大同时运行数。

</details>


<a id="chapter-40"></a>

## 第 40 章 · Node.js 与文件操作

### 1. 核心知识

Node 提供文件、网络和进程 API。异步 I/O 适合服务端请求路径；大文件优先考虑流和背压。


![工程化流水线](images/chapter-40.png)

### 2. 示例代码

```javascript
import {readFile} from 'node:fs/promises';
try{const text=await readFile('package.json','utf8');console.log(text.length);}catch(e){console.log(e.code);}
```

### 3. 常见错误与边界

同步文件操作可能阻塞服务线程；用户提供的路径必须经过约束。

### 4. 进阶理解

流的管道应处理读取、写入及错误传播。Node 的 pipeline 可以协调资源销毁和背压，比手动监听 data 再写入目标流更不容易遗漏错误。

### 5. 动手实验：先预测，再运行

```javascript
// demo.mjs：需要同目录有 input.txt
import {createReadStream,createWriteStream} from 'node:fs';
import {pipeline} from 'node:stream/promises';
await pipeline(createReadStream('input.txt'),createWriteStream('output.txt'));
```

<details>
<summary>查看实验结果和解释</summary>

将文件通过流复制，失败时 pipeline 拒绝；运行前创建 input.txt。

</details>

### 6. 章节练习

**问题：** 为何读取文件需要指定 utf8？

<details>
<summary>查看参考答案</summary>

否则默认返回 Buffer；文本解码应使用明确编码。

</details>


<a id="chapter-41"></a>

## 第 41 章 · 工程化与兼容性

### 1. 核心知识

语法转译和 API polyfill 是不同问题。构建工具处理依赖、资源、代码分割和产物；目标环境决定兼容策略。

### 2. 示例代码

```javascript
// 示例：按能力判断，不依赖 UA
const supportsClone=typeof globalThis.structuredClone==='function';
console.log(supportsClone);
// 对旧环境提供经过验证的替代实现。
```

### 3. 常见错误与边界

Babel 能转译许多语法但不会自动实现所有浏览器 API；Proxy 不能完整 polyfill。

### 4. 进阶理解

工程配置要把开发和生产差异明确化。浏览器端的环境变量会被打包进可读产物，不能保存服务端密钥。代码分割可减少首屏加载量，但过多小分块也会增加请求和调度开销。

### 5. 动手实验：先预测，再运行

```javascript
const features={worker:typeof Worker!=='undefined',proxy:typeof Proxy!=='undefined'};
console.log(features);
```

<details>
<summary>查看实验结果和解释</summary>

先做能力检测，再按功能设计降级；不能仅依据浏览器名称判断。

</details>

### 6. 章节练习

**问题：** 如何验证旧 Android WebView 支持情况？

<details>
<summary>查看参考答案</summary>

制定最低版本、检查特性支持、检查构建产物并在真实设备运行测试。

</details>


---

<a id="projects"></a>

# 第七篇 · 综合项目与手写题

## 项目一：发布订阅中心 EventBus

发布订阅将事件发出者与接收者解耦。实现时明确事件名、重复订阅策略、解除订阅、监听器异常及发布过程中修改订阅集合的行为。这里采用 Set 去重，发布时快照监听器，异常同步向上传播。不同业务如果需要隔离监听器异常，应额外定义错误回调。

```javascript
class EventBus {
  #events = new Map();
  on(type, listener) {
    if (typeof listener !== 'function') throw new TypeError('listener');
    if (!this.#events.has(type)) this.#events.set(type, new Set());
    this.#events.get(type).add(listener);
    return () => this.off(type, listener);
  }
  off(type, listener) {
    const set = this.#events.get(type);
    if (!set) return;
    set.delete(listener);
    if (!set.size) this.#events.delete(type);
  }
  emit(type, ...args) {
    for (const listener of [...(this.#events.get(type) ?? [])]) {
      listener(...args);
    }
  }
  once(type, listener) {
    const dispose = this.on(type, (...args) => {
      dispose();
      listener(...args);
    });
    return dispose;
  }
}
const bus = new EventBus();
const off = bus.on('change', x => console.log('change', x));
bus.once('change', x => console.log('once', x));
bus.emit('change', 1);
bus.emit('change', 2);
off();
bus.emit('change', 3);
```

**结果：** change 1、once 1、change 2。once 必须在调用监听器之前注销，避免监听器内部再次 emit 造成重复触发。off 返回的清理函数可以放入组件卸载逻辑。

**练习：** 一个监听器在 emit 时注销另一个监听器，本轮还会运行吗？

**解答：** 会，因为已经生成监听器快照。下一轮才不再运行被移除的监听器。若产品希望即时生效，则迭代时再次检查集合是否包含该监听器，并编写回归测试。

## 项目二：LRU 缓存

目标：以固定容量保存最近访问的数据。Map 保留插入顺序，通过 delete + set 将访问键移动到尾部。容量超过限制时删除最早插入的键。此实现区分不存在和缓存值为 undefined 的情况，调用者可用 has 检查。

```javascript
class LRU {
  #map = new Map();
  constructor(capacity) {
    if (!Number.isInteger(capacity) || capacity < 1) throw new RangeError('capacity');
    this.capacity = capacity;
  }
  has(key) { return this.#map.has(key); }
  get(key) {
    if (!this.has(key)) return undefined;
    const value = this.#map.get(key);
    this.#map.delete(key);
    this.#map.set(key, value);
    return value;
  }
  set(key, value) {
    this.#map.delete(key);
    this.#map.set(key, value);
    while (this.#map.size > this.capacity) {
      this.#map.delete(this.#map.keys().next().value);
    }
  }
}
const cache = new LRU(2);
cache.set('a', 1);
cache.set('b', 2);
cache.get('a');
cache.set('c', 3);
console.log(cache.has('a'), cache.has('b'), cache.has('c'));
```

**答案：** true、false、true。b 最久未访问。工程中还需要考虑容量是否代表条目数或字节数、数据是否过期、缓存是否按用户隔离等问题。Map 的平均访问复杂度应为次线性，常见实现接近常数时间，不能简单保证任何情况下 O(1)。

**拓展题：** 如何避免相同缓存键的多个并发请求？

**参考解答：** 为在途请求维护一个 Map，值为 Promise。命中时共享 Promise，完成后删除对应的在途条目；失败不应长期缓存。缓存键必须包含所有影响返回结果的参数和权限上下文。

## 项目三：实现带取消的搜索控制器

用户连续输入时，防抖减少请求数量，AbortController 减少无效请求，序号机制避免竞态。三者并不相互替代。下面的控制器将 UI 的提交与请求逻辑解耦，便于在 React 或 Vue 中复用。

```javascript
function createSearch(request, commit, onError, delay = 250) {
  let version = 0;
  let controller;
  let timer;
  function cancel() {
    version++;
    clearTimeout(timer);
    controller?.abort();
  }
  function search(query) {
    cancel();
    const id = version;
    timer = setTimeout(async () => {
      const current = new AbortController();
      controller = current;
      try {
        const result = await request(query, current.signal);
        if (id === version && !current.signal.aborted) commit(result);
      } catch (error) {
        if (id === version && !current.signal.aborted) onError(error);
      }
    }, delay);
  }
  return { search, cancel };
}
const searcher = createSearch(
  async (q, signal) => {
    // 示例模拟服务端；真实场景将 signal 传给 fetch。
    if (signal.aborted) throw new Error('cancelled');
    return [q];
  },
  console.log,
  console.error,
  20
);
searcher.search('j');
searcher.search('js');
```

**预期结果：** 只提交 ['js']。组件卸载时调用 cancel；若底层不支持取消，序号机制仍阻止旧结果提交。若 commit 或 onError 自身抛异常，需要根据应用错误边界另行处理。

## 项目四：数组数据分析与前端状态归一化

对于订单列表，需要按用户分组、统计已支付金额并保持输入不可变。将数据归一化为 Map，可让频繁按 ID 查找的业务避免反复遍历数组。金额统一采用整数分。

```javascript
const orders = [
  { id: 1, user: 'u1', cents: 1200, paid: true },
  { id: 2, user: 'u2', cents: 500, paid: false },
  { id: 3, user: 'u1', cents: 800, paid: true },
];
function summarize(orders) {
  const byId = new Map();
  const byUser = new Map();
  for (const order of orders) {
    if (byId.has(order.id)) throw new Error('duplicate id');
    byId.set(order.id, order);
    const old = byUser.get(order.user) ?? { count: 0, paidCents: 0 };
    byUser.set(order.user, {
      count: old.count + 1,
      paidCents: old.paidCents + (order.paid ? order.cents : 0),
    });
  }
  return { byId, byUser };
}
const result = summarize(orders);
console.log(result.byUser.get('u1'));
```

**解答：** u1 的 count 为 2，paidCents 为 2000。注意 Map 中仍保存原订单引用；如果外部代码修改订单对象，索引也会观察到修改。真实状态管理中应明确不可变契约。

## 项目五：手写简化版 Promise.all

下面实现组合行为，不是完整 Promise/A+ 实现。它应兼容普通值、thenable、空数组，并且结果保持输入顺序。使用原生 Promise.resolve 负责吸收 thenable，避免重复实现复杂的 Promise 解析过程。

```javascript
function all(iterable) {
  return new Promise((resolve, reject) => {
    const items = Array.from(iterable);
    if (items.length === 0) { resolve([]); return; }
    const result = new Array(items.length);
    let remaining = items.length;
    items.forEach((item, index) => {
      Promise.resolve(item).then(value => {
        result[index] = value;
        if (--remaining === 0) resolve(result);
      }, reject);
    });
  });
}
all([Promise.resolve('A'), 2, Promise.resolve('C')]).then(console.log);
all([]).then(console.log);
all([Promise.reject(new Error('fail'))]).catch(e => console.log(e.message));
```

**边界说明：** 该教学版本使用 Array.from 一次物化输入，在任意迭代器、副作用时序、非 iterable 的类数组对象等细节上并不完全等同于原生 Promise.all。不要覆盖原生方法。正式开发使用平台提供的原生组合 API。

## 项目六：实现简单响应式数据

Vue 等框架的响应式系统涉及依赖收集、触发更新、调度、嵌套对象、数组、集合和生命周期。以下仅模拟单层对象变化通知，不是完整框架实现。

```javascript
function observable(data, notify) {
  return new Proxy(data, {
    set(target, key, value, receiver) {
      const old = Reflect.get(target, key, receiver);
      const ok = Reflect.set(target, key, value, receiver);
      if (ok && !Object.is(old, value)) notify(key, value, old);
      return ok;
    }
  });
}
const state = observable({ count: 0 }, console.log);
state.count = 1;
state.count = 1;
state.count = 2;
```

**结果：** 第一次和第三次修改产生通知。第二次值相同，不触发。如何实现依赖收集？在 get 中记录当前正在执行的 effect 对该属性的依赖，在 set 中按属性索引触发依赖。正式实现必须处理 effect 清理、嵌套 effect、循环触发和调度。

<a id="reference"></a>

# 第八篇 · API 速查与学习路线

| 需求 | 优先考虑 | 注意点 |
| --- | --- | --- |
| 数组转换 | map | 返回新数组 |
| 筛选 | filter | 保留匹配项 |
| 查找单项 | find | 未找到为 undefined |
| 检查存在 | some / includes | 对象比较按引用 |
| 累积统计 | reduce | 建议给初始值 |
| 排序 | sort / toSorted | sort 修改原数组，注意兼容性 |
| 去重 | Set | 对象按身份比较 |
| 字典索引 | Map | 键类型灵活 |
| 属性检查 | Object.hasOwn | 兼容旧环境时使用 hasOwnProperty.call |
| 默认值 | ?? | 保留 0、false 和空字符串 |
| 并发等待 | Promise.all | 任一失败则拒绝 |
| 部分成功 | Promise.allSettled | 逐项判断 status |
| 请求取消 | AbortController | 底层需要支持 signal |
| 结构化复制 | structuredClone | 不支持函数、DOM 节点 |
| 持久化 | IndexedDB | 注意事务生命周期 |
| 后台计算 | Worker | 不能直接操作 DOM |

## 四周学习安排

- 第 1 周：变量、类型、函数、对象、数组；完成订单统计和数据转换练习。
- 第 2 周：闭包、this、原型、类、Promise、事件循环；逐行预测输出并验证。
- 第 3 周：DOM、事件、网络、缓存、并发任务池；完成搜索控制器与 LRU。
- 第 4 周：Worker、内存、测试、安全、Node、构建；为前面的实战补充边界测试。

## 参考资料

- [MDN JavaScript 指南](https://developer.mozilla.org/zh-CN/docs/Web/JavaScript/Guide)
- [ECMAScript 语言规范](https://tc39.es/ecma262/)
- [HTML 标准](https://html.spec.whatwg.org/)
- [Node.js API 文档](https://nodejs.org/api/)

以上链接用于继续学习；本手册不是标准全文，也不是对所有 API 的穷举。具体浏览器和运行时版本支持情况请以目标环境测试及官方兼容性数据为准。
