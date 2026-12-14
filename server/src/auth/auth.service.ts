import {
  Injectable,
  UnauthorizedException,
  ForbiddenException,
  BadRequestException,
} from '@nestjs/common';
import { TokenService } from './token.service';
import { WechatService } from './wechat.service';
import { verifyPassword } from './password.util';
import { UserService } from '../user/user.service';
import { User } from '../user/user.entity';
import { AuthUser } from './decorators';

@Injectable()
export class AuthService {
  constructor(
    private readonly wechat: WechatService,
    private readonly users: UserService,
    private readonly token: TokenService,
  ) {}

  /** 小程序登录：code → openid → 查/建用户 → 签发 token */
  async login(code: string) {
    const session = await this.wechat.code2Session(code);
    const user = await this.users.findOrCreateByOpenid(
      session.openid,
      session.unionid,
    );
    const token = this.signToken(user);
    return { token, userInfo: this.toUserInfo(user) };
  }

  /** 账号密码自助注册（普通用户，强制 isAdmin=false，可选校验 AUTH_INVITE_CODES 邀请码） */
  async register(data: {
    username: string;
    password: string;
    nickname?: string;
    inviteCode?: string;
  }) {
    const username = (data?.username || '').trim();
    const password = typeof data?.password === 'string' ? data.password : '';
    if (username.length < 2 || username.length > 32) {
      throw new BadRequestException('用户名长度须为 2–32 个字符');
    }
    if (!/^[a-zA-Z0-9_.\u4e00-\u9fa5-]+$/.test(username)) {
      throw new BadRequestException('用户名仅支持中英文、数字、下划线或连字符');
    }
    if (password.length < 6 || password.length > 64 || !password.trim()) {
      throw new BadRequestException('密码须为 6–64 位，不能全部为空格');
    }
    const rawInvites = (process.env.AUTH_INVITE_CODES || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    if (rawInvites.length > 0 && !rawInvites.includes((data?.inviteCode || '').trim())) {
      throw new ForbiddenException('邀请码无效或已过期');
    }
    const user = await this.users.createAccount({
      username,
      password,
      nickname: data?.nickname?.trim() || username,
      isAdmin: false,
      openidPrefix: 'web',
    });
    const token = this.signToken(user);
    return { token, userInfo: this.toUserInfo(user) };
  }

  /** 后台 / Web 账号密码登录 */
  async adminLogin(username: string, password: string) {
    if (!username || !password) {
      throw new UnauthorizedException('账号或密码不能为空');
    }
    const user = await this.users.findByUsername(username);
    if (!user || !verifyPassword(password, user.password)) {
      throw new UnauthorizedException('账号或密码错误');
    }
    if (user.status !== 1) {
      throw new ForbiddenException('账号已被禁用');
    }
    const token = this.signToken(user);
    return { token, userInfo: this.toUserInfo(user) };
  }

  /** 绑定手机号 */
  async bindPhone(userId: number, code: string) {
    if (typeof code !== 'string' || !code.trim() || code.length > 512) throw new BadRequestException('请通过微信授权获取手机号');
    const user = await this.users.findById(userId);
    if (user.status !== 1) throw new ForbiddenException('账号已被禁用');
    const phone = await this.wechat.getPhoneNumber(code);
    await this.users.update(userId, { phone });
    return { phone };
  }

  /** 把角色和权限拍平进 JWT 载荷，守卫无需再查库 */
  signToken(user: User): string {
    const roles = (user.roles || []).map((r) => r.code);
    const permissions = [
      ...new Set(
        (user.roles || []).flatMap((r) =>
          (r.permissions || []).map((p) => p.code),
        ),
      ),
    ];
    const payload: AuthUser = {
      userId: user.id,
      openid: user.openid,
      roles,
      permissions,
    };
    return this.token.sign(payload);
  }

  private toUserInfo(user: User) {
    return {
      id: user.id,
      openid: user.openid,
      username: user.username,
      nickname: user.nickname,
      avatar: user.avatar,
      gender: user.gender,
      phone: user.phone,
      roles: (user.roles || []).map((r) => ({ code: r.code, name: r.name })),
    };
  }
}
