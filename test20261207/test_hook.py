


def test1(a ,b , c, hook=None):

    if hook:
        res = hook(a,b,c)
        return res

    return a + b + c



def hook(a ,b , c):
    return a + b + 5*c





print(test1(1,2,3))
print(test1(1,2,3,hook))
